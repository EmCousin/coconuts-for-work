"""Usage of each agent by day, read from the rows of TURN_USAGE.

Each row is one turn or one model call: the `usage` of a `done` event of the gateway (record_gateway_usage), a run that
`coconuts usage record` reports (record_outside_run), or a model call of Coconuts (decide.MODEL_CALLS). It has the tokens,
the model, and the cost when the harness gives one (an estimate). A row without a cost gets an estimate from the price
file (PRICES) when a report reads it. Coconuts opens no session store of a harness: the store of a harness is a copy.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
import logging
import math
from pathlib import Path
import threading
import time
import unicodedata
from urllib.parse import unquote

from .profiles import ProfileError, read_regular
from .service_base import OWN, WORK_CHAT
from .decide import MODEL_CALLS

DEFAULT_DAYS = 30
MAX_DAYS = 90
# The days of the report that usage_summary slices: `coconuts spend` gives at most half of them, so a period has
# the period before it.
USAGE_DAYS = 84
# A report keeps its answer this long. The app asks again when a page opens.
CACHE_SECONDS = 60
TOKEN_FIELDS = ('input_tokens', 'output_tokens', 'cache_read_tokens', 'cache_write_tokens', 'reasoning_tokens')
COUNT_FIELDS = ('turns', 'model_calls', 'tool_calls', 'working_seconds')
# One row for each turn of the bridge that a runner ran. A NULL cost is a cost that the harness did not give. `totals`
# holds the totals of the harness session (`session`) after the turn, for a harness that reports those
# (record_turn_usage). `starter` is the member ID of the person whose message started the run, `system` for a run
# that no person started (a routine, a small model call of Coconuts), and '' when it is unknown.
TURN_USAGE = '''
CREATE TABLE IF NOT EXISTS turn_usage (turn_id TEXT PRIMARY KEY, bot_id TEXT NOT NULL, chat_id TEXT NOT NULL,
    harness TEXT NOT NULL, model TEXT NOT NULL, provider TEXT NOT NULL, input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL, cache_read_tokens INTEGER NOT NULL, cache_write_tokens INTEGER NOT NULL,
    reasoning_tokens INTEGER NOT NULL, cost_usd REAL, started_at REAL NOT NULL, ended_at REAL NOT NULL, session TEXT,
    totals TEXT, starter TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS turn_usage_bot ON turn_usage (bot_id, started_at);
CREATE INDEX IF NOT EXISTS turn_usage_session ON turn_usage (harness, session) WHERE totals IS NOT NULL;
'''
LOG = logging.getLogger(__name__)
# The prices of a runner turn whose harness gave no cost, in US dollars per million tokens. The file next to this code
# is the default. A file of the same name in the data folder replaces its entries (an agent or the person edits it).
PRICES = Path(__file__).with_name('prices.json')
PRICE_NAMES = dict(input_tokens='input', output_tokens='output', cache_read_tokens='cache_read',
                   cache_write_tokens='cache_write')
_PRICES: dict = {}


def _rate(value) -> float:
    """A price of a million tokens: a number from 0 to 1,000,000. Anything else makes the file invalid."""
    rate = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
    if rate is None or not 0 <= rate <= 1_000_000:
        raise ValueError(f'Not a price: {value!r}')
    return rate


def _price_file(path: Path) -> dict:
    """The prices of each (model, provider) of a price file, read once for each change of the file. A missing file, a
    placeholder file and a file that cannot be read (a link, a special file, more than 1 MiB, a bad price) have no
    prices."""
    try:
        stat = path.stat(follow_symlinks=False)
    except OSError:
        return {}
    key, hit = (stat.st_mtime_ns, stat.st_size), _PRICES.get(path)
    if hit and hit[0] == key:
        return hit[1]
    try:
        data = json.loads(read_regular(path, path.name, 1024 * 1024, 'The price file'))
        prices = {} if data.get('placeholder') else {
            (str(entry['model']), str(entry['provider'])): dict(
                {field: _rate(entry[name]) for field, name in PRICE_NAMES.items()},
                reasoning_tokens=_rate(entry.get('reasoning', entry['output']))) for entry in data['models']}
    except (OSError, ValueError, OverflowError, KeyError, TypeError, AttributeError, ProfileError):
        LOG.warning('The price file %s cannot be read. Coconuts uses the prices of the default file.', path)
        prices = {}
    _PRICES[path] = (key, prices)
    return prices


def _prices(root) -> dict:
    """The prices of the default file, with those of the file of the data folder over them."""
    return {**_price_file(PRICES), **_price_file(Path(root) / PRICES.name)}


def _price_of(prices: dict, run: dict) -> dict | None:
    return prices.get((run['model'], run['provider'])) or prices.get((run['model'], '*'))


def named(runs: list[dict]) -> list[dict]:
    """The rows, each one without a model with the model and the provider of the turn of the same chat and harness
    nearest before it, else nearest after it. mote names its model when a session starts, so a later turn of the
    session comes without one, and such a turn had no price: its reply showed tokens in place of dollars. A chat runs
    on one model unless a person changes it, so this is an estimate, as each cost from the price file is. A row whose
    chat has no model at all stays as it is."""
    chats: dict = {}
    for run in sorted(runs, key=lambda run: run['started_at']):
        chats.setdefault((run.get('chat_id'), run.get('harness')), []).append(run)
    for rows in chats.values():
        known = None
        for run in rows:
            if run['model']:
                known = run
            elif known:
                run['model'], run['provider'] = known['model'], run['provider'] or known['provider']
        after = None
        for run in reversed(rows):
            if run['model']:
                after = run
            elif after:
                run['model'], run['provider'] = after['model'], run['provider'] or after['provider']
    return runs


def priced(runs: list[dict], root) -> list[dict]:
    """The rows of turn_usage, each one without a cost with the cost of its tokens at the prices of today when its model
    has a price. The report marks that cost as an estimate. Coconuts stores no such cost, so a new price changes the
    cost of past days too. A row without tokens (a turn that Coconuts could not measure) keeps an unknown cost. The
    report of the projects keeps its answer CACHE_SECONDS, so a price edit shows there within one minute."""
    prices = _prices(root)
    for run in named(runs):
        price = _price_of(prices, run)
        if run['cost_usd'] is None and price and any(run[field] for field in TOKEN_FIELDS):
            run['cost_usd'] = sum(run[field] * price[field] for field in TOKEN_FIELDS) / 1_000_000
    return runs


# The newest turns of a chat that chat_costs lists. The totals count each turn.
CHAT_TURNS = 100
# A reply of a turn is written from a little before the start of the turn (the clocks of two threads) to a little after
# its end (the last message, then the `done` with the usage).
REPLY_BEFORE, REPLY_AFTER = 2.0, 10.0


def chat_costs(runs: list[dict], replies: list[tuple[str, float]], root) -> dict:
    """What one chat cost, for the app: the total, and each turn with the reply that it wrote. `runs` are the rows of
    turn_usage of the chat (runs_of), and `replies` the messages of the agent in it, each with its entry ID and the
    Unix time of its writing. The reply of a turn is its last message; a turn that wrote none (only a file, or a turn
    that failed) has `message` None and counts in the total. A cost that the harness did not give is an estimate
    from the price file (priced), marked `estimated`; without a price it is None, and `cost_known` of the chat is false
    when no turn has a cost. `split` of a turn is its cost by kind of token. A turn that names no model takes the
    model of its chat (named)."""
    given, prices = {run['turn_id'] for run in runs if run['cost_usd'] is not None}, _prices(root)
    runs = sorted(priced(runs, root), key=lambda run: run['ended_at'])
    replies, taken, turns = sorted(replies, key=lambda reply: reply[1]), set(), []
    for run, after in zip(runs, [*runs[1:], None]):
        # The turns of a chat run one after another: a reply from the start of the next turn on is of that turn.
        until = min(run['ended_at'] + REPLY_AFTER, after['started_at'] if after else math.inf)
        wrote = [entry for entry, at in replies if run['started_at'] - REPLY_BEFORE <= at <= until
                 and entry not in taken and (after is None or at < after['started_at'])]
        taken.update(wrote)
        cost = run['cost_usd']
        # What each kind of token paid, at the prices of today and in the measure of the cost of the turn, so a person
        # sees what to change. None without a price.
        price = _price_of(prices, run)
        parts = {field: run[field] * price[field] / 1_000_000 for field in TOKEN_FIELDS} if price else {}
        scale = cost / sum(parts.values()) if cost and sum(parts.values()) > 0 else None
        turns.append(dict(split=None if scale is None else {field: round(part * scale, 4) for field, part in parts.items()}, **dict(message=wrote[-1] if wrote else None, cost_usd=None if cost is None else round(cost, 4),
                          estimated=cost is not None and run['turn_id'] not in given, model=run['model'],
                          **{field: run[field] for field in TOKEN_FIELDS},
                          seconds=round(max(0.0, run['ended_at'] - run['started_at'])), ended_at=run['ended_at'])))
    known = [turn['cost_usd'] for turn in turns if turn['cost_usd'] is not None]
    return dict(cost_usd=round(sum(known), 4), cost_known=bool(known),
                cost_estimated=any(turn['estimated'] for turn in turns),
                tokens=sum(turn[field] for turn in turns for field in TOKEN_FIELDS if field != 'reasoning_tokens'),
                turns=turns[-CHAT_TURNS:], turn_count=len(turns))


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


def open_turn_usage(db) -> None:
    """Make TURN_USAGE, and add `starter` to the table of an older build."""
    db.executescript(TURN_USAGE)
    if 'starter' not in _columns(db, 'turn_usage'):
        db.execute("ALTER TABLE turn_usage ADD COLUMN starter TEXT NOT NULL DEFAULT ''")


def _day(timestamp):
    return datetime.fromtimestamp(timestamp).date()


def _empty_day(day):
    return dict(day=day.isoformat(), cost_usd=0.0, **{field: 0 for field in COUNT_FIELDS + TOKEN_FIELDS})


def _usage_row(model, provider, values):
    status, actual, estimated = values.get('cost_status'), values.get('actual_cost_usd') or 0, values.get('estimated_cost_usd')
    # The harness stores a cost of 0 for a call without a price: with the status `unknown`, or with no status (an
    # auxiliary call, or a row from before the status).
    if not actual and not estimated and status in (None, '', 'unknown'):
        estimated = None
    # The harness knows the real cost of a few providers. For the others it estimates from its price list, or knows none.
    cost, known, exact = (actual, True, True) if actual else (estimated or 0, estimated is not None, False)
    tokens = {field: int(values.get(field) or 0) for field in TOKEN_FIELDS}
    # Usage included in a plan (a sign-in subscription) has no cost for each turn: the harness stores 0 with `included`.
    plan = not cost and status == 'included'
    return dict(model=model or '', provider=provider or '', cost_usd=float(cost), cost_known=known, cost_exact=exact,
                plan=bool(plan), **tokens)


def read_usage(days=DEFAULT_DAYS, now=None, runs=()):
    """The usage of one agent for the last `days` days in the time of the Mac, the oldest day first. `runs` are the rows
    of turn_usage of the agent (runs_of)."""
    now = time.time() if now is None else now
    today = _day(now)
    window = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
    result = {day: _empty_day(day) for day in window}
    models, cost_known, cost_exact = {}, False, True
    rows_by = {}
    usage, owners, calls = {}, {}, {}
    # Each turn counts as a session of its own with one model call on the day that it started.
    for run in runs:
        key, day = 'run ' + run['turn_id'], _day(run['started_at'])
        # A turn is never on a plan: a cost of 0 is a price of 0, and no price is an unknown cost.
        usage[key] = [_usage_row(run['model'], run['provider'], dict(run, estimated_cost_usd=run['cost_usd'], cost_status='runner'))]
        calls[key], owners[key] = {day: 1}, run['chat_id']
        if day in result:
            result[day]['turns'] += 1
            result[day]['model_calls'] += 1
            result[day]['working_seconds'] += max(0, run['ended_at'] - run['started_at'])
    for session_id, rows in usage.items():
        per_day = calls[session_id]
        total = sum(per_day.values())
        for day, count in per_day.items():
            entry = result.get(day)
            if entry is None:
                continue
            share = count / total
            for row in rows:
                for field in TOKEN_FIELDS:
                    entry[field] += row[field] * share
                entry['cost_usd'] += row['cost_usd'] * share
                spent = rows_by.setdefault((owners.get(session_id, ''), row['model'], day.isoformat()),
                                           dict(cost_usd=0.0, tokens=0.0, free=0.0, costs=set()))
                # How the cost of the row is known: exact, estimate, none (the harness has no price) or runner (no price in
                # the price file). A record without tokens and without a cost has no tag.
                if row['cost_usd'] or any(row[field] for field in TOKEN_FIELDS):
                    spent['costs'].add('plan' if row.get('plan') else ('exact' if row['cost_exact'] else 'estimate') if row['cost_known']
                                       else 'runner' if session_id.startswith('run ') else 'none')
                spent['cost_usd'] += row['cost_usd'] * share
                tokens = sum(row[field] for field in TOKEN_FIELDS if field != 'reasoning_tokens') * share
                spent['tokens'] += tokens
                # Tokens without a cost, for example of a sign-in plan of the harness.
                spent['free'] += 0 if row['cost_known'] and not row.get('plan') else tokens
                cost_known = cost_known or row['cost_known']
                cost_exact = cost_exact and row['cost_exact']
                model = models.setdefault((row['model'], row['provider']), dict(
                    model=row['model'], provider=row['provider'], cost_usd=0.0, **{field: 0 for field in TOKEN_FIELDS}))
                for field in TOKEN_FIELDS:
                    model[field] += row[field] * share
                model['cost_usd'] += row['cost_usd'] * share
    report = _report(result, models, cost_known, cost_known and cost_exact)
    report['rows'] = [dict(chat=key[0], model=key[1], day=key[2], cost_usd=round(value['cost_usd'], 4),
                           tokens=round(value['tokens']), costs=sorted(value['costs']),
                           no_cost_tokens=round(value['free']))
                      for key, value in sorted(rows_by.items()) if value['cost_usd'] > 0 or value['tokens'] >= 1]
    return report


def _report(result, models, cost_known, cost_exact):
    def rounded(entry):
        return {key: round(value, 4) if key == 'cost_usd' else round(value) if isinstance(value, float) else value
                for key, value in entry.items()}
    rows = sorted(models.values(), key=lambda model: (-model['cost_usd'], -model['input_tokens'] - model['output_tokens'], model['model']))
    return dict(days=[rounded(entry) for _, entry in sorted(result.items())],
                models=[rounded(model) for model in rows if model['model']],
                cost_known=cost_known, cost_estimated=cost_known and not cost_exact)


def runs_of(db, bot_id, chat_id=None, since=0.0) -> list[dict]:
    """The rows of turn_usage of an agent, or of one chat of it, that started at `since` or later."""
    query, values = 'SELECT * FROM turn_usage WHERE bot_id=? AND started_at>=?', (bot_id, since)
    if chat_id is not None:
        query, values = query + ' AND chat_id=?', values + (chat_id,)
    cursor = db.execute(query, values)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def runs_of_chat(db, chat_id: str) -> list[dict]:
    """The rows of turn_usage of one chat, whichever agent the rows count under."""
    cursor = db.execute('SELECT * FROM turn_usage WHERE chat_id=?', (chat_id,))
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def member_names(db) -> dict:
    """The name of each member ID that the spaces of this Mac show (team_names), and of each phone member (team_phones,
    only on a Mac with the phones of the members). A member ID with two names, in two spaces, gets one of them. Two
    member IDs of one person stay two."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN "
                                           "('team_names', 'team_phones')")}
    names = dict(db.execute('SELECT member, name FROM team_phones')) if 'team_phones' in tables else {}
    if 'team_names' in tables:
        names.update(db.execute("SELECT member, name FROM team_names WHERE kind='member'"))
    return names


def _numbers(values: dict) -> dict:
    """The tokens and the cost of a usage report of a harness, with the same numbers for each model."""
    return dict({field: int(values.get(field) or 0) for field in TOKEN_FIELDS}, cost_usd=values.get('cost_usd'),
                models={name: _numbers(model) for name, model in (values.get('models') or {}).items()})


def _less(now: dict, before: dict) -> dict:
    """What a turn added to the totals of its session: `now` less `before`, never below zero."""
    cost, earlier = now['cost_usd'], before.get('cost_usd')
    return dict({field: max(0, now[field] - int(before.get(field) or 0)) for field in TOKEN_FIELDS},
                cost_usd=None if cost is None else max(0.0, cost - (earlier or 0)),
                models={name: _less(model, (before.get('models') or {}).get(name) or {})
                        for name, model in now['models'].items()})


# The fields of the `usage` of a `done` event of the gateway (record_gateway_usage).
# The bounds of one report: far above one turn, low enough that the sums of a report stay exact.
MAX_TOKENS, MAX_COST = 10 ** 12, 1_000_000
GATEWAY_USAGE = {'harness', 'model', 'provider', 'session', 'total', 'resumed', 'cost_usd', *TOKEN_FIELDS}


def checked_usage(data, known: set) -> dict:
    """The token counts of a usage report from outside Coconuts, with only the fields `known`. Each name is null or
    has at most 200 characters, a cost is null or a number from 0 to MAX_COST, and a token count is a whole number
    from 0 to MAX_TOKENS. Raises ValueError with the reason."""
    if not isinstance(data, dict) or set(data) - known:
        raise ValueError('Send only ' + ', '.join(sorted(known)) + '.')
    tokens = {field: data.get(field, 0) for field in TOKEN_FIELDS}
    if any(isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_TOKENS
           for value in tokens.values()):
        raise ValueError(f'Each token count must be a whole number from 0 to {MAX_TOKENS:,}.')
    if any(data.get(name) is not None and not (isinstance(data[name], str) and len(data[name]) <= 200)
           for name in ('run', 'harness', 'model', 'provider', 'session')):
        raise ValueError('run, harness, model, provider and session must each be text of at most 200 characters.')
    if any(not isinstance(data.get(name, False), bool) for name in ('total', 'resumed')) or (
            data.get('total') and not data.get('session')):
        raise ValueError('total and resumed must be true or false, and total true needs a session.')
    cost = data.get('cost_usd')
    if cost is not None and (isinstance(cost, bool) or not isinstance(cost, (int, float)) or not 0 <= cost <= MAX_COST):
        raise ValueError(f'cost_usd must be a number from 0 to {MAX_COST:,}.')
    return tokens


class UsageRecord:
    """The rows of turn_usage: `record_turn_usage`, `record_gateway_usage` and `record_outside_run`. A model call of
    Coconuts writes its own row (decide.record)."""

    def record_turn_usage(self, turn_id: str, chat_id: str, harness: str, spent: dict, started_at: float,
                          ended_at: float | None = None, starter: str = '') -> bool:
        """Keep the usage of one turn that a plugin of a harness ran (gateway_bridge.py), or of one outside run
        (record_outside_run), once for each turn. A turn without tokens and without a cost writes nothing. A fault here never stops a
        turn. `starter` is the starter of the run (TURN_USAGE).

        With `total`, the harness reported the totals of its session `session`, not of the turn. The row then keeps
        those totals, and its numbers are the change since the last row of that session. A session that Coconuts started
        has no earlier usage. A resumed session without such a row began before Coconuts kept its usage, so what its turn
        added is unknown: the row keeps the totals as the base of the next turn and counts no tokens and no cost. A
        total below the last one (a session that lost its totals) counts zero and becomes the new base. The model of the
        turn is the model that added the most cost, then the most tokens, in the turn. True when this call wrote the row."""
        now = _numbers(spent)
        if not any(now[field] for field in TOKEN_FIELDS) and now['cost_usd'] is None:
            return False
        try:
            with self.transaction():
                # The chat of an outside run is `<bot>:work:<name>` (record_outside_run), and a chat of a space is
                # `<bot>:team:...` (team_turns.chat_id). An ID of an agent has no `:`.
                chat = self._get('bots', chat_id.split(':', 1)[0])
                bot_id, part, totals = chat.get('chat_of') or chat['id'], now, None
                if spent.get('total'):
                    totals = json.dumps(now)
                    # The base is the highest stored totals, not the newest row: the counters of a session only grow,
                    # and a turn can commit after a later turn. A turn below a stored total so counts zero. Two agents,
                    # or two chats of one agent, can have a session of one name, so the base is of this chat.
                    stored = [json.loads(row[0]) for row in self.db.execute(
                        'SELECT totals FROM turn_usage WHERE harness=? AND session=? AND bot_id=? AND chat_id=? '
                        'AND totals IS NOT NULL', (harness, spent.get('session'), bot_id, chat_id))]
                    before = (max(stored, key=lambda totals: (sum(totals[field] for field in TOKEN_FIELDS),
                                                              totals['cost_usd'] or 0)) if stored
                              else None if spent.get('resumed') else {})
                    part = _numbers({}) if before is None else _less(now, before)
                added = {name: model for name, model in part['models'].items()
                         if model['cost_usd'] or any(model[field] for field in TOKEN_FIELDS)}
                model = max(added, default=spent.get('model') or '', key=lambda name: (
                    added[name]['cost_usd'] or 0, sum(added[name][field] for field in TOKEN_FIELDS)))
                wrote = self.db.execute(
                    'INSERT OR IGNORE INTO turn_usage (turn_id, bot_id, chat_id, harness, model, provider, '
                    + ', '.join(TOKEN_FIELDS) + ', cost_usd, started_at, ended_at, session, totals, starter) VALUES ('
                    + ','.join('?' * 17) + ')',
                    (turn_id, bot_id, chat_id, harness, str(model),
                     str(spent.get('provider') or ''), *[part[field] for field in TOKEN_FIELDS],
                     None if part['cost_usd'] is None else float(part['cost_usd']), started_at,
                     time.time() if ended_at is None else ended_at,
                     spent.get('session'), totals, starter)).rowcount == 1
            if wrote:
                self.usage_wrote()
            return wrote
        except Exception:
            LOG.exception('The usage of a %s turn was not kept.', harness)
            return False

    def usage_wrote(self) -> None:
        """A row of turn_usage was written: the next report reads it, and a report that read before it stores no
        cache (_usage_state)."""
        with self.lock:
            self._usage_writes = getattr(self, '_usage_writes', 0) + 1
            self.__dict__.pop('_usage_cache', None)

    def record_gateway_usage(self, turn_id: str, chat_id: str, starter: str, data, started_at: float) -> None:
        """The `usage` of a `done` event of the gateway (gateway_bridge.GatewayBridge.event), with the fields of
        GATEWAY_USAGE, as a runner passes them to record_turn_usage. `harness` names the harness. A bad object loses
        the row, never the turn."""
        try:
            checked_usage(data, GATEWAY_USAGE)
            if not isinstance(data.get('harness'), str) or not data['harness'].strip():
                raise ValueError('Name the harness.')
        except ValueError as error:
            LOG.warning('The usage of gateway turn %s was not kept: %s', turn_id, error)
            return
        self.record_turn_usage(turn_id, chat_id, data['harness'], data, started_at, starter=starter)

    def _usage_agent(self, ref: str) -> tuple[str, str]:
        """The ID and the name of the agent that a path names: by ID, else by name, as `coconuts agent` shows it (case and
        canonical form of the text do not matter). Several agents can have one name, for example a deleted one and a
        new one: the tool does not guess, it asks for the ID. An archived agent counts."""
        from .service_base import ServiceError

        def named(bot):
            # The Coconut agent of an older store is always called Coconut. Here no agent is a further chat.
            return 'Coconut' if bot.get('coconut_chat') else bot['name']

        def same(text):
            return unicodedata.normalize('NFC', unicodedata.normalize('NFC', text).casefold())
        with self.lock:
            try:
                bot = self._get('bots', ref)
            except ServiceError:
                bot = None
            if bot and not (bot.get('_deleted') or bot.get('chat_of')):
                return bot['id'], named(bot)
            found = [(bot['id'], name) for bot in self._all('bots') if not bot.get('_deleted') and not bot.get('chat_of')
                     for name in [named(bot)] if same(name) == same(ref)]
        if len(found) > 1:
            raise ServiceError(409, f'More than one agent of this Mac has the name {ref}. Nothing changed. Run '
                               'coconuts usage record --agent <ID> with one of these IDs: '
                               + ', '.join(agent[0] for agent in found) + '.')
        if not found:
            raise ServiceError(404, f'No agent of this Mac has the name or ID {ref}. Run coconuts company --json (field '
                               'mac_bots) to see them.')
        return found[0]

    def record_outside_run(self, ref: str, data) -> dict:
        """`POST /v1/agents/<name or ID>/usage` (`coconuts usage record`): the usage of one run that Coconuts did not
        start, for example a helper `mote` that a script of the agent starts. It is a bridge: when Coconuts starts helpers through
        its runner, the runner records them, and this route goes.

        The row goes through record_turn_usage, so the prices, the report and coconut_read_usage count it as any turn.
        Its chat is `<agent>:work:helper-<run>`, or `helper-<session>` with `total`, so a resumed session finds its
        base (record_turn_usage): it counts under the agent, and in no chat of the app. Its numbers are
        those of the run alone, so it keeps no `totals`, unless `total` is true: then they are the counters of the whole
        session `session`, as mote keeps them, and the row counts what they added since the last row of that session (a
        session that a script resumed). `run` is the key: the same run a second time changes nothing, and the same run
        with other numbers or another agent is a conflict. A script, not a person, starts the run, so its starter is
        `system`. A row of an earlier build keeps '', and a repeat compares no starter."""
        from .service_base import ServiceError
        try:
            tokens = checked_usage(data, {'harness', 'model', 'provider', 'run', 'session', 'total', 'started_at',
                                          'ended_at', *TOKEN_FIELDS})
        except ValueError as error:
            raise ServiceError(400, str(error)) from None
        run, harness, model = (data.get(name) for name in ('run', 'harness', 'model'))
        if not all(isinstance(value, str) and value.strip() for value in (run, harness, model)):
            raise ServiceError(400, 'run, harness and model must each have 1 to 200 characters.')
        times = [data.get('started_at'), data.get('ended_at')]
        # From 2001 to a day from now: a time in milliseconds, or far ahead, would break the days of the report.
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
               or not 1e9 <= value <= time.time() + 86400 for value in times) or times[1] < times[0]:
            raise ServiceError(400, 'started_at and ended_at must be Unix seconds (not milliseconds), not in the '
                               'future, and the end not before the start.')
        if not any(tokens.values()):
            raise ServiceError(400, 'This run has no tokens, so there is nothing to record.')
        bot_id, agent = self._usage_agent(unquote(ref))
        turn_id = 'outside:' + run
        place = data.get('session') if data.get('total') else run
        if self.record_turn_usage(turn_id, f'{bot_id}{WORK_CHAT}helper-{place}', harness,
                                  dict(tokens, model=model, provider=data.get('provider') or '',
                                       session=data.get('session'), total=data.get('total', False)),
                                  float(times[0]), float(times[1]), starter='system'):
            return dict(recorded=True, run=run, agent=bot_id, name=agent)
        with self.lock:
            row = self.db.execute('SELECT bot_id, model, provider, started_at, ended_at, harness, session, totals, '
                                 + ', '.join(TOKEN_FIELDS) + ' FROM turn_usage WHERE turn_id=?', (turn_id,)).fetchone()
        if row is None:
            raise ServiceError(503, 'Coconuts could not keep the usage of this run. Try again with the same run.')
        stored = json.loads(row[7]) if row[7] else dict(zip(TOKEN_FIELDS, row[8:]))
        if (tuple(row[:7]) != (bot_id, model, data.get('provider') or '', float(times[0]), float(times[1]), harness,
                               data.get('session')) or bool(row[7]) != bool(data.get('total'))
                or any(int(stored.get(field) or 0) != tokens[field] for field in TOKEN_FIELDS)):
            raise ServiceError(409, f'The run {run} is recorded already, with other numbers or for another agent. '
                               'Give each run its own --run.')
        return dict(recorded=False, run=run, agent=bot_id, name=agent)


class Usage(UsageRecord):
    """`GET /v1/usage`: the usage of each agent of this Mac, and of each person of its spaces."""

    def usage_report(self, days=DEFAULT_DAYS, now=None) -> dict:
        return self._usage_state(days, now)[0]

    def _usage_state(self, days, now=None) -> tuple[dict, list]:
        """The report, and each row of turn_usage of its days (priced), from one read of the database: a summary
        takes its harnesses and starters from the same rows as its total. They are cached together."""
        days = max(1, min(int(days), MAX_DAYS))
        current = time.time() if now is None else now
        guard = self.__dict__.setdefault('_usage_guard', threading.Lock())
        with guard:
            cached = getattr(self, '_usage_cache', None)
            if cached and cached[0] == days and now is None and current - cached[1] < CACHE_SECONDS:
                return cached[2:]
            writes = getattr(self, '_usage_writes', 0)
            since = current - (days + 1) * 86400
            with self._read_view() as view, view._read_transaction():
                # The rows of each agent (turn_usage), from a day before the window, as a day is local time. A model
                # call of Coconuts (the Decisions call, a chat title) is no turn of an agent: the rows of each kind of
                # call count as one agent.
                runs = {agent['id']: priced(runs_of(view.db, agent['id'], since=since), self.root)
                        for agent in view._all('bots') if not agent.get('_deleted') and not agent.get('chat_of')}
                runs.update({call: priced(runs_of(view.db, call, since=since), self.root) for call in MODEL_CALLS})
                cursor = view.db.execute('SELECT * FROM turn_usage WHERE started_at>=?', (since,))
                names = [column[0] for column in cursor.description]
                rows = priced([dict(zip(names, row)) for row in cursor], self.root)
            agents = {ref: read_usage(days, current, runs=listed) for ref, listed in runs.items() if listed}
            report = dict(days=days, today=date.fromtimestamp(current).isoformat(), agents=agents)
            with self.lock:
                if now is None and getattr(self, '_usage_writes', 0) == writes:
                    self._usage_cache = (days, current, report, rows)
            return report, rows

    def usage_summary(self, days=7) -> dict:
        """coconut_read_usage and `coconuts spend` (GET /v1/agents/usage): the spend of the last `days` days. The
        tool reads the usage and does the sums; the guide (skills/coconut/references/spend-page.md) says what a Spend
        page shows. Any agent can use it, for example to answer a question in a chat. Each row of `starters` has
        `name`: the name of the member with that ID (member_names), else None. It slices the report of the app
        (USAGE_DAYS), so it shares its cache.
        The cost of the total, an agent or a model is "exact", "estimate", "partial" (only the known part: some tokens
        have no cost, for example on a sign-in plan), "plan" or "unknown" (cost_usd None for both). `change` is the percent against the
        `days` days before, only when both periods have a cost for every token. An agent or a model under one cent and
        under 1% of the tokens has `small` true. `price_file` names the file that prices a runner
        turn without a price."""
        from .service_base import ServiceError
        try:
            days = max(1, min(int(days or 7), USAGE_DAYS // 2))
        except (TypeError, ValueError):
            raise ServiceError(400, 'days must be a whole number.') from None
        report, recorded = self._usage_state(USAGE_DAYS)
        with self._read_view() as view, view._read_transaction():
            names = {bot['id']: bot['name'] for bot in view._all('bots')}
            people = member_names(view.db)

        def status(costs):
            known, unknown = costs & {'exact', 'estimate'}, costs & {'none', 'runner', 'plan'}
            if not known and unknown:
                return 'plan' if unknown == {'plan'} else 'unknown'
            return 'partial' if unknown else 'estimate' if 'estimate' in known else 'exact'

        def change(cost, before, priced):
            return round(100 * (cost - before) / before) if before and priced else None

        agents, models, costs, free_before = [], {}, set(), 0
        for bot_id, usage in report['agents'].items():
            now, before = usage['days'][-days:], usage['days'][-2 * days:-days]
            # A runner turn whose model the harness did not name counts under "unknown model".
            rows = [dict(row, model=row['model'] or 'unknown model') for row in usage.get('rows', ())
                    if row['day'] >= before[0]['day']]
            current = [row for row in rows if row['day'] >= now[0]['day']]
            cost, turns = sum(day['cost_usd'] for day in now), sum(day['turns'] for day in now)
            earlier = sum(day['cost_usd'] for day in before)
            free = sum(row['no_cost_tokens'] for row in current)
            earlier_free = sum(row['no_cost_tokens'] for row in rows) - free
            free_before += earlier_free
            if not (cost or turns or earlier or current):
                continue
            agent = dict(agent=names.get(bot_id, bot_id), cost_usd=round(cost, 4), before_usd=round(earlier, 4),
                         change=change(cost, earlier, not free and not earlier_free), turns=turns,
                         turn_cost_usd=round(cost / turns, 4) if turns else None,
                         cost=status(set().union(*(row['costs'] for row in current))),
                         tokens=sum(row['tokens'] for row in current), no_cost_tokens=free, days=now)
            agents.append(agent)
            for row in current:
                model = models.setdefault(row['model'], dict(model=row['model'], cost_usd=0.0, tokens=0,
                                                             no_cost_tokens=0, cost=set()))
                for field in ('cost_usd', 'tokens', 'no_cost_tokens'):
                    model[field] += row[field]
                model['cost'] |= set(row['costs'])
                costs |= set(row['costs'])
        cost, before = sum(agent['cost_usd'] for agent in agents), sum(agent['before_usd'] for agent in agents)
        tokens, free = sum(agent['tokens'] for agent in agents), sum(agent['no_cost_tokens'] for agent in agents)
        runner = any('runner' in model['cost'] for model in models.values())
        for item in agents + list(models.values()):
            item['cost'] = status(item['cost']) if isinstance(item['cost'], set) else item['cost']
            if item['cost'] in ('unknown', 'plan'):
                item.update({key: None for key in ('cost_usd', 'before_usd', 'change', 'turn_cost_usd') if key in item})
            elif 'model' in item:
                item['cost_usd'] = round(item['cost_usd'], 4)

        for item in agents + list(models.values()):
            item['small'] = item['cost_usd'] is not None and item['cost_usd'] < 0.01 and item['tokens'] < tokens / 100
        listed = sorted(agents, key=lambda agent: (-(agent['cost_usd'] or 0), -agent['tokens']))
        ranked = sorted(models.values(), key=lambda model: (-(model['cost_usd'] or 0), -model['tokens']))
        daily = [dict(day=day['day'], agent=agent['agent'], cost_usd=round(day['cost_usd'], 4))
                 for agent in listed if agent['cost_usd'] is not None for day in agent['days']]
        for agent in agents:
            del agent['days']
        last = date.fromisoformat(report['today'])
        first = last - timedelta(days=days - 1)
        harnesses, starters = self._harness_usage(recorded, first, last, cost, tokens,
                                                  sum(agent['turns'] for agent in agents),
                                                  set(names) | set(MODEL_CALLS), set(report['agents']))
        return dict(
            start=first.isoformat(), end=report['today'],
            total=dict(**({'cost_usd': None, 'before_usd': None} if status(costs) in ('unknown', 'plan') else
                          {'cost_usd': round(cost, 4), 'before_usd': round(before, 4)}),
                       change=change(cost, before, not free and not free_before), turns=sum(a['turns'] for a in agents),
                       cost=status(costs), tokens=tokens, no_cost_tokens=free,
                       no_cost_share=100 * free // tokens if tokens else None),
            agents=listed, models=ranked, daily=daily, harnesses=harnesses,
            starters=[dict(by, name=people.get(by['starter'])) for by in starters],
            **({'price_file': str(Path(self.root) / PRICES.name)} if runner else {}))

    def _harness_usage(self, rows: list, first: date, last: date, cost: float, tokens: int, turns: int, agents: set,
                       counted: set) -> tuple[list, list]:
        """The spend of each harness from the day `first` to the day `last`, for usage_summary: the turns of each
        harness that a runner ran (`rows` of the report, _usage_state), with their tokens by kind, and the
        harness for the rest of the total, whose tokens the harness counts only as a total. Only the turns of the chats
        of the report count. Then the rows of the agents of the report (`counted`) by `starter` (`starter`,
        `cost_usd`, `turns`, `tokens`, `no_cost_turns`): only recorded turns, so they need not add up to the total.
        A starter whose turns have no price has `cost_usd` None."""
        since, until = (datetime.combine(day, datetime.min.time()).timestamp() for day in (first, last + timedelta(1)))
        runs = [run for run in rows if since <= run['started_at'] < until]
        found, starters = {}, {}
        for run in runs:
            if run['bot_id'] not in agents:
                continue
            spent = sum(run[field] or 0 for field in TOKEN_FIELDS if field != 'reasoning_tokens')
            if run['bot_id'] in counted:
                by = starters.setdefault(run['starter'], dict(starter=run['starter'], cost_usd=None, turns=0, tokens=0,
                                                              no_cost_turns=0))
                by['turns'], by['tokens'] = by['turns'] + 1, by['tokens'] + spent
                if run['cost_usd'] is None:
                    by['no_cost_turns'] += 1
                else:
                    by['cost_usd'] = (by['cost_usd'] or 0) + run['cost_usd']
            item = found.setdefault(run['harness'], dict(harness=run['harness'], cost_usd=0.0, turns=0, tokens=0,
                                                         no_cost_turns=0, seconds=0.0,
                                                         **{field: 0 for field in TOKEN_FIELDS}))
            item['turns'] += 1
            item['seconds'] += max(0.0, run['ended_at'] - run['started_at'])
            item['tokens'] += spent
            for field in TOKEN_FIELDS:
                item[field] += run[field] or 0
            if run['cost_usd'] is None:
                item['no_cost_turns'] += 1
            else:
                item['cost_usd'] += run['cost_usd']
        other = dict(harness=OWN, cost_usd=max(0.0, cost - sum(item['cost_usd'] for item in found.values())),
                      turns=max(0, turns - sum(item['turns'] for item in found.values())),
                      tokens=max(0, tokens - sum(item['tokens'] for item in found.values())))
        result = [other] + sorted(found.values(), key=lambda item: -item['turns'])
        for item in result:
            # A harness whose turns have no price has an unknown cost, never $0 (price_file).
            known = item['turns'] - item.get('no_cost_turns', 0)
            item['cost_usd'] = round(item['cost_usd'], 4) if known or not item['turns'] else None
            item['turn_cost_usd'] = round(item['cost_usd'] / known, 4) if known and item['cost_usd'] is not None \
                else None
            item['turn_tokens'] = round(item['tokens'] / item['turns']) if item['turns'] else None
            if 'seconds' in item:
                item['turn_seconds'] = round(item.pop('seconds') / item['turns']) if item['turns'] else None
        return ([item for item in result if item['turns'] or item['cost_usd']],
                sorted((dict(by, cost_usd=None if by['cost_usd'] is None else round(by['cost_usd'], 4))
                        for by in starters.values()), key=lambda by: (-(by['cost_usd'] or 0), -by['tokens'])))
