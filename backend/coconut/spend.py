"""The AI spend of a space over time: `GET /v1/team/rooms/<room>/spend` for the phone of a member, and
`GET /v1/agents/spend` for a tool of this Mac (`coconuts spend --range`).

It reads the rows of turn_usage (usage.py) of two periods in one query: the period that the answer shows and the
equal period before it. It gives the facts and does the sums: the total with what the harness gave and what the price
file estimates, the buckets over time, and the same turns by agent, by chat, by model and by kind of token, with the
dearest turns. A turn without a price for its model is counted as such (`no_price_turns`), never as $0. The words of
a screen are the work of the app.

What a member sees (the owner, 2026-12-06: each member of a space of the Mac may see its spend): every sum of the
space. A chat row has the title only for a conversation of the reader and for a group chat that the reader is in. The
chats of the other members are one row, `private`, with no title, no ID, no member and no number of chats.
"""
from __future__ import annotations

import contextlib
import heapq
import math
import sqlite3
import time
from pathlib import Path

from .decide import MODEL_CALLS
from .service_base import ServiceError
from .usage import TOKEN_FIELDS, _price_of, _prices, priced

# The step of a bucket in seconds and the number of buckets of each range. A day is the hours of today, a week the
# last 7 days with today, a month the last 30 days with today.
RANGES = {'day': (3600, 24), 'week': (86400, 7), 'month': (86400, 30)}
# The columns that a report needs. `totals`, the counters of a harness session, stays in the table.
COLUMNS = ('turn_id, bot_id, chat_id, harness, model, provider, ' + ', '.join(TOKEN_FIELDS)
           + ', cost_usd, started_at, ended_at, starter')
# The dearest turns, the chats and the models of one answer.
TOP_TURNS, MAX_CHATS, MAX_MODELS = 12, 30, 20
# An answer is kept this long, or until the next turn is recorded (Usage.usage_wrote): a screen that opens twice in a
# minute reads the table once, and the read after a turn has that turn.
CACHE_SECONDS = 60
# The kinds of token that have a price of their own. Reasoning tokens are in the output of each provider of the price file.
KINDS = tuple(field for field in TOKEN_FIELDS if field != 'reasoning_tokens')
MAX_OFFSET = 14 * 60


def checked(range_name, offset) -> tuple[str, int | None]:
    """The range and the offset of a request: `range` is day, week or month (day when it is not given), and `tz` is
    the minutes that the clock of the reader is east of UTC, from -840 to 840 (None: the zone of this Mac)."""
    name = 'day' if range_name in (None, '') else range_name
    if name not in RANGES:
        raise ServiceError(400, 'range must be day, week or month.')
    if offset in (None, ''):
        return name, None
    try:
        minutes = int(offset)
    except (TypeError, ValueError):
        minutes = None
    if minutes is None or not -MAX_OFFSET <= minutes <= MAX_OFFSET:
        raise ServiceError(400, 'tz must be the minutes east of UTC, from -840 to 840.')
    return name, minutes


def mac_offset(now: float) -> int:
    """The minutes that the clock of this Mac is east of UTC at `now`."""
    return int((time.localtime(now).tm_gmtoff or 0) // 60)


def window(range_name: str, now: float, offset: int) -> tuple[float, float, int, int]:
    """The start and the end of the range in Unix seconds, the step of a bucket and the number of buckets. A day starts
    at midnight of the clock that is `offset` minutes east of UTC. The offset is one number for the whole range, so
    in a week with a change of the clocks the days before the change start one hour off."""
    step, count = RANGES[range_name]
    midnight = math.floor((now + offset * 60) / 86400) * 86400 - offset * 60
    end = midnight + 86400
    return end - step * count, end, step, count


def rows_since(db, since: float) -> list[dict]:
    """The rows of turn_usage that started at `since` or later, with the columns of a report."""
    cursor = db.execute(f'SELECT {COLUMNS} FROM turn_usage WHERE started_at>=?', (since,))
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def _sum() -> dict:
    return dict(cost_usd=0.0, before_usd=0.0, turns=0, tokens=0, no_price_turns=0, estimated=False)


def _add(into: dict, run: dict, tokens: int) -> None:
    into['turns'] += 1
    into['tokens'] += tokens
    if run['cost_usd'] is None:
        into['no_price_turns'] += 1
    else:
        into['cost_usd'] += run['cost_usd']
        into['estimated'] = into['estimated'] or run['estimated']


def _rounded(item: dict, total: float) -> dict:
    """A row of a breakdown: its sums to four places, and `share`, its percent of the spend of the range (None while
    the range has no spend)."""
    item['cost_usd'], item['before_usd'] = round(item['cost_usd'], 4), round(item['before_usd'], 4)
    item['share'] = round(100 * item['cost_usd'] / total) if total > 0 else None
    if 'split' in item:
        item['split'] = {field: round(value, 4) for field, value in item['split'].items()}
    return item


def _ranked(items, total: float, limit: int | None = None) -> list[dict]:
    rows = sorted(items, key=lambda item: (-item['cost_usd'], -item['tokens'], str(item.get('key', item.get('model', '')))))
    rows = [row for row in rows if row['turns'] or row['before_usd']]
    return [_rounded(row, total) for row in rows[:limit]]


def spend(runs: list[dict], root, range_name: str, now: float, offset: int, place) -> dict:
    """The spend of one range. `runs` are rows of turn_usage from the start of the period before the range on
    (rows_since). `place(run)` is the chat of a row as the reader may see it, or None for a row that does not count:
    a dict with `key` (rows with one key are one row of `chats`), `kind`, `agent` (the key of a row of `agents`),
    `agent_name`, and what names the chat (`title`, `bot`, `thread`, `group`, `member_name`).

    A turn counts in the bucket of its start. `before_usd` is the whole period before the range, and
    `before_to_now_usd` that period up to the same point as now, which `change` (a percent) compares with. `pace`
    is a projection, not a fact: for a day the total of today at the rate so far (None in the first three hours), for
    a week or a month the spend of 30 days at the rate of the range. The rate counts from the first recorded turn when
    the record starts inside the range."""
    start, end, step, count = window(range_name, now, offset)
    span = end - start
    given = {run['turn_id'] for run in runs if run['cost_usd'] is not None}
    prices = _prices(root)
    runs = priced(runs, root)
    total = dict(_sum(), known_usd=0.0, estimated_usd=0.0, before_to_now_usd=0.0, no_price_tokens=0)
    buckets = [dict(start=start + index * step, cost_usd=0.0, before_usd=0.0, turns=0, no_price_turns=0)
               for index in range(count)]
    agents, chats, models, work = {}, {}, {}, {}
    kinds = {field: dict(kind=field[:-len('_tokens')], tokens=0, cost_usd=0.0) for field in KINDS}
    top, first = [], None
    for run in runs:
        at = run['started_at']
        if not start - span <= at < end:
            continue
        seen = place(run)
        if seen is None:
            continue
        first = at if first is None else min(first, at)
        cost, model = run['cost_usd'], run['model'] or ''
        run['estimated'] = cost is not None and run['turn_id'] not in given
        agent = agents.setdefault(seen['agent'], dict(_sum(), id=seen['agent'], name=seen['agent_name']))
        chat = chats.get(seen['key'])
        if chat is None:
            chat = chats[seen['key']] = dict(_sum(), **{name: value for name, value in seen.items()
                                                        if name not in ('agent', 'agent_name')},
                                             agent='' if seen['kind'] == 'private' else seen['agent_name'],
                                             chats=set(),
                                             split={field: 0.0 for field in KINDS})
        by_model = models.setdefault(model, dict(_sum(), model=model, output_tokens=0))
        kind = work.setdefault(seen['kind'], dict(_sum(), kind=seen['kind']))
        if at < start:
            if cost is not None:
                for item in (total, agent, chat, by_model, kind, buckets[int((at - (start - span)) // step)]):
                    item['before_usd'] += cost
                if at < now - span:
                    total['before_to_now_usd'] += cost
            continue
        tokens = sum(run[field] or 0 for field in KINDS)
        for item in (total, agent, chat, by_model, kind):
            _add(item, run, tokens)
        chat['chats'].add(run['chat_id'])
        by_model['output_tokens'] += run['output_tokens'] or 0
        bucket = buckets[min(count - 1, int((at - start) // step))]
        bucket['turns'] += 1
        # What each kind of token paid, at the prices of today and in the measure of the cost of the turn, as the
        # cost of a chat has it (usage.chat_costs).
        price = _price_of(prices, run)
        parts = {field: (run[field] or 0) * price[field] / 1_000_000 for field in KINDS} if price else {}
        scale = cost / sum(parts.values()) if cost and sum(parts.values()) > 0 else None
        split = None if scale is None else {field: part * scale for field, part in parts.items()}
        for field in KINDS:
            kinds[field]['tokens'] += run[field] or 0
            if split:
                kinds[field]['cost_usd'] += split[field]
                chat['split'][field] += split[field]
        if cost is None:
            bucket['no_price_turns'] += 1
            total['no_price_tokens'] += tokens
            continue
        bucket['cost_usd'] += cost
        total['estimated_usd' if run['estimated'] else 'known_usd'] += cost
        item = (cost, run['turn_id'], run, seen, split)
        if len(top) < TOP_TURNS:
            heapq.heappush(top, item[:2] + (item,))
        elif item[:2] > top[0][:2]:
            heapq.heapreplace(top, item[:2] + (item,))
    cost = total['cost_usd']
    # The pace counts only the time that has a record: from the first recorded turn, when that is inside the range.
    since = max(start, first) if first is not None else start
    passed = min(now, end) - since
    if range_name == 'day':
        pace = dict(usd=round(cost / (now - start) * span, 4), days=1) if now - start >= 3 * 3600 and cost else None
    else:
        pace = dict(usd=round(cost / passed * 30 * 86400, 4), days=30) if passed >= 86400 and cost else None
    before = total['before_to_now_usd']
    turns = []
    for _, _, (cost_usd, _, run, seen, split) in sorted(top, reverse=True):
        turns.append(dict(
            chat=seen['key'], kind=seen['kind'], agent=seen['agent_name'],
            **{name: seen[name] for name in ('title', 'bot', 'thread', 'group', 'member_name') if name in seen},
            cost_usd=round(cost_usd, 4), estimated=run['estimated'], model=run['model'] or '',
            seconds=round(max(0.0, run['ended_at'] - run['started_at'])), started_at=run['started_at'],
            **{field: run[field] or 0 for field in TOKEN_FIELDS},
            split=None if split is None else {field: round(value, 4) for field, value in split.items()}))
    listed = _ranked(chats.values(), cost, MAX_CHATS)
    for chat in listed:
        # How many chats one row stands for (the runs of the helpers of an agent). The row of the chats of the other
        # members has no number: a member does not learn how many chats another member has.
        held = chat.pop('chats')
        if chat['kind'] != 'private':
            chat['chats'] = len(held)
    return dict(
        range=range_name, bucket='hour' if step == 3600 else 'day', utc_offset_minutes=offset, start=start, end=end,
        now=now,
        total=dict(cost_usd=round(cost, 4), known_usd=round(total['known_usd'], 4),
                   estimated_usd=round(total['estimated_usd'], 4), turns=total['turns'], tokens=total['tokens'],
                   no_price_turns=total['no_price_turns'], no_price_tokens=total['no_price_tokens'],
                   before_usd=round(total['before_usd'], 4), before_to_now_usd=round(before, 4),
                   change=round(100 * (cost - before) / before) if before > 0 else None, pace=pace),
        buckets=[dict(bucket, cost_usd=round(bucket['cost_usd'], 4), before_usd=round(bucket['before_usd'], 4))
                 for bucket in buckets],
        agents=_ranked(agents.values(), cost), chats=listed, chat_count=len(chats),
        models=_ranked(models.values(), cost, MAX_MODELS),
        kinds=[dict(kind, cost_usd=round(kind['cost_usd'], 4),
                    share=round(100 * kind['cost_usd'] / cost) if cost > 0 else None) for kind in kinds.values()],
        work=_ranked(work.values(), cost), turns=turns)


def _chat_parts(run: dict) -> list[str]:
    """The parts of the chat ID of a row after the ID of its agent: `team`, the space, `direct` and the member (and
    the conversation), or `group` and the group (team_turns.chat_id); `work` and the name of an outside run."""
    bot, chat = run['bot_id'], run['chat_id'] or ''
    return chat[len(bot) + 1:].split(':') if chat.startswith(bot + ':') else []


class Spend:
    """The spend routes of Service."""

    def _spend_rows(self, since: float) -> list[dict]:
        """The rows from `since` on, read on a connection of its own: a month of turns is a long read, and it must not
        hold the service lock (CONTRIBUTING.md)."""
        path = Path(self.root) / 'coconut.sqlite3'
        with contextlib.closing(sqlite3.connect(f'{path.resolve().as_uri()}?mode=ro', uri=True, timeout=10)) as db:
            return rows_since(db, since)

    def _spend(self, key: tuple, range_name, offset, place, now: float | None = None) -> dict:
        range_name, offset = checked(range_name, offset)
        current = time.time() if now is None else now
        offset = mac_offset(current) if offset is None else offset
        key = (*key, range_name, offset)
        with self.lock:
            cache = self.__dict__.setdefault('_spend_cache', {})
            # The number of usage rows that this service wrote (Usage.usage_wrote). An answer of before a row is old.
            writes = getattr(self, '_usage_writes', 0)
            kept = cache.get(key)
            if kept and now is None and kept[2] == writes and 0 <= current - kept[0] < CACHE_SECONDS:
                return kept[1]
        start, end, _, _ = window(range_name, current, offset)
        answer = spend(self._spend_rows(start - (end - start)), self.root, range_name, current, offset, place)
        if now is None:
            with self.lock:
                for old in [old for old, (at, _, wrote) in cache.items()
                            if current - at >= CACHE_SECONDS or wrote != writes]:
                    del cache[old]
                # A row that came while this read ran may not be in the answer, so the answer is not kept.
                if getattr(self, '_usage_writes', 0) == writes:
                    cache[key] = (current, answer, writes)
        return answer

    def spend_report(self, range_name=None, offset=None, now: float | None = None) -> dict:
        """GET /v1/agents/spend?range=day|week|month&tz=<minutes east of UTC> for a tool of this Mac (`coconuts spend
        --range`): the spend of every agent of this Mac, as `spend` gives it. A chat of a member has the name of the
        member (`member_name`), and no chat has a title: an agent that answers one member reads this answer too."""
        from .usage import member_names
        with self.lock:
            names = {bot['id']: bot['name'] for bot in self._all('bots') if not bot.get('chat_of')}
            people = member_names(self.db)

        def place(run):
            bot, parts = run['bot_id'], _chat_parts(run)
            if bot in MODEL_CALLS:
                return dict(key=f'coconuts:{bot}', kind='coconuts', agent='coconuts', agent_name='Coconuts', title=bot)
            base = dict(agent=bot, agent_name=names.get(bot, bot))
            if len(parts) >= 4 and parts[0] == 'team' and parts[2] == 'group':
                return dict(base, key=run['chat_id'], kind='group')
            if len(parts) >= 4 and parts[0] == 'team' and parts[2] == 'direct':
                return dict(base, key=run['chat_id'], kind='direct', member_name=people.get(parts[3]),
                            thread=parts[4] if len(parts) > 4 else 'main')
            return dict(base, key=f'work:{bot}', kind='work')
        return self._spend(('mac',), range_name, offset, place, now)

    def _phone_spend(self, space: str, member: str, data: dict, now: float | None = None) -> dict:
        """GET /v1/team/rooms/<room>/spend?range=day|week|month&tz=<minutes east of UTC> for the phone of a member:
        the spend of the agents that this Mac shares with the space, as `spend` gives it. A row of `chats` is `direct`
        (a conversation of the reader: `bot`, `thread`, `title`), `group` (a group chat that the reader is in:
        `group`, `title`), `work` (the runs outside a chat of one agent), `coconuts` (the model calls of Coconuts for
        the members of the space: titles, suggestions) or `private`: every chat of the other members as one row."""
        from .team_pages import team_id
        with self.lock:
            row = self.team_store.room(space)
            shares = self.team_store.shares(space)
            names = self._phone_names(row) if row else {}
            members = {person['member'] for person in (*self.team_store.members(space),
                                                         *self._team_phone_members(space))}
            titles = {(share, thread): title for share, thread, title in self.db.execute(
                'SELECT bot, thread, title FROM team_direct_threads WHERE room=? AND member=?', (space, member))}
            groups = dict(self.db.execute('''SELECT g.id, g.name FROM team_groups g JOIN team_group_members m
                ON m.room=g.room AND m.grp=g.id WHERE g.room=? AND m.member=?''', (space, member)).fetchall()) \
                if getattr(self.team_store, 'groups', False) else {}
        private = dict(key='private', kind='private')

        def place(run):
            bot, parts = run['bot_id'], _chat_parts(run)
            if bot in MODEL_CALLS:
                return dict(key=f'coconuts:{bot}', kind='coconuts', agent='coconuts', agent_name='Coconuts',
                            title=bot) if run['starter'] in members else None
            share = shares.get(bot)
            if share is None:
                return None
            base = dict(agent=team_id(space, share), agent_name=names.get(share) or 'Agent')
            if parts[:1] == ['team']:
                if len(parts) < 4 or parts[1] != space:
                    return None
                if parts[2] == 'group' and parts[3] in groups:
                    return dict(base, key=f'group:{parts[3]}', kind='group', group=parts[3], title=groups[parts[3]])
                if parts[2] == 'direct' and parts[3] == member:
                    thread = parts[4] if len(parts) > 4 else ''
                    return dict(base, key=f'direct:{base["agent"]}:{thread or "main"}', kind='direct',
                                bot=base['agent'], thread=thread or 'main', title=titles.get((share, thread)) or None)
                return dict(base, **private)
            return dict(base, key=f'work:{base["agent"]}', kind='work')
        return dict(room=space, **self._spend(('space', space, member), data.get('range'), data.get('tz'), place, now))
