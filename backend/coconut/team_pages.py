"""The agents and the pages that this Mac shares with its spaces (docs/team-log.md, "Agents and pages").

The agents of this Mac are the space's. A tool shares an agent with a space (`POST /v1/team/rooms/<room>/bots`), and
each page of the agent with the audience "team" goes to each space of the agent.

The Mac keeps one kept `bot` entry for each agent in the log of the space, and one kept `page` entry for each shared
page. A save or a share changes only the store and calls team_wake, because it holds a transaction and no call to
the relay or the helper holds the lock of the service. The sync pass then makes the log equal to what this Mac wants
to share (TeamPages._team_publish). It derives both sides each time, from the agents, the pages, the shares and the
own entries of the store, so it keeps no second copy of that state.

The Library of the phone also shows the space pages of the other Macs (team_library and team_page). TeamStore keeps
the rows that it reads.
"""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile

from .arrangement import NAME, STARTER_LAYOUT, read as read_layout
from .documents import expired
from .team_relay import MAX_NUMBER, TeamRelayError
from .team_store import ACTIVE, MEMBER_LIMITS, unicode_text
from .team_sync import encode_payload

STARTER = Path(__file__).resolve().parents[2] / 'skills/coconut/references/starter-space'


# The relay takes a body of at most 1 MiB. The body is the payload and 97 bytes: the version, the epoch, the nonce,
# the tag and the signature.
MAX_PAYLOAD = 1024 * 1024 - 97
# The longest values that a page entry can get after its save. The check of a save uses them.
WIDEST = {'version': MAX_NUMBER, 'expires_at': '0000-00-00T00:00:00Z'}
WIDEST_BOT = '0' * 32
WIDEST_AT = '0000-00-00T00:00:00.000000Z'
# The ID that the phone gets for a space page or a space agent: "t-", the space ID, "-", the entry ID. It is unique for
# each entry of each space and safe in a URL path. The ID of a local page is a UUID, which never starts with "t".
TEAM_ID = re.compile(r't-([a-f0-9]{64})-([a-f0-9]{32})')
# The longest agent ID that a share takes, so a long value does not reach SQLite. Each is a UUID.
MAX_BOT_ID = 200
# The answer of the routes that share one page (team.py).
NO_PAGE_SHARE = 'Each page of an agent here goes to the people of the companies of the agent. Save the page with audience "people".'

log = logging.getLogger(__name__)


def team_id(room: str, entry: str) -> str:
    return f't-{room}-{entry}'


def team_ids(value) -> tuple[str, str] | None:
    """The space ID and the entry ID of a space page ID, or None for another ID."""
    match = TEAM_ID.fullmatch(value) if isinstance(value, str) else None
    return match.groups() if match else None


def bot_entry(bot: dict, open: bool = False) -> dict:
    """The fields of the `bot` entry of an agent of this Mac.

    An agent can have a longer name, avatar or color than a `member` entry takes, so the entry gets the start of each.
    A lone surrogate becomes U+FFFD, because UTF-8 cannot encode it and the other Macs refuse it.

    `open` marks an agent that answers each member in the team chat: an agent whose record has `chat` true
    (service.py). The same agent answers direct messages, so the entry also gets `direct`.
    """
    fields = {'kind': 'bot'}
    for name, limit in MEMBER_LIMITS.items():
        value = bot.get(name)
        value = value if isinstance(value, str) else ''
        fields[name] = ''.join('�' if '\ud800' <= character <= '\udfff' else character
                               for character in value[:limit])
    if open:
        fields['open'] = fields['direct'] = True
    return fields


def page_entry(page: dict, content: str, bot: str) -> dict:
    """The fields of the `page` entry of a page. `bot` is the entry ID of the `bot` entry of its agent."""
    return {'kind': 'page', 'bot': bot, 'key': page['key'], 'title': page['title'],
            'format': page['format'], 'summary': page.get('summary'), 'content': content,
            'version': page['version'], 'expires_at': page.get('expires_at')}


def payload_problem(fields: dict) -> str | None:
    """Why the payload of an entry cannot go to the relay, or None. It takes the longest `rev` and `at`."""
    try:
        size = len(encode_payload(fields, MAX_NUMBER, WIDEST_AT))
    except UnicodeEncodeError:
        return 'The page has text that is not valid Unicode.'
    if size > MAX_PAYLOAD:
        return (f'The page is too large to share: it needs {size} bytes, and the limit is {MAX_PAYLOAD}. '
                'Keep less data in the page.')
    return None


class TeamPages:
    """The agents that this Mac shares, and the sync step that writes their entries. Team mixes this class in."""

    def _init_team_pages(self):
        # For each space: the writes that the relay refused, by entry ID, each with the form that it refused. The Mac
        # does not send that form again. A new form, for example a new version of the page, tries again.
        self._team_refusals: dict[str, dict[str, dict]] = {}

    def _starter_tabs(self, bot_id: str) -> tuple[list[dict], list[dict]]:
        """Return the visible starter tabs and those that still need a page."""
        tabs = json.loads(STARTER_LAYOUT.read_text())['tabs']
        # A private or expired page keeps its key and audience. A tab can only point to a live space page.
        available = []
        missing = []
        for tab in tabs:
            page = self._pages.of_key(bot_id, tab['key'])
            if page is not None and (page.get('audience') != 'team' or expired(page, self._now())):
                continue
            available.append(tab)
            if page is None:
                missing.append(tab)
        return available, missing

    def _start_space_pages(self, agent: dict) -> None:
        """Give a new space its layout and pages while the first agent share holds the transaction."""
        folder = Path(agent.get('folder') or agent['home'])
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / NAME
        available, missing = self._starter_tabs(agent['id'])
        layout = {'tabs': available}
        # A retry after a failed commit can find the layout file already in place.
        existing = read_layout(path)['arrangement']
        if os.path.lexists(path) and (existing is None or ('tabs' in existing and existing['tabs'] != available)):
            return
        if missing:
            board = (STARTER.parent / 'board.html').read_text()
            for tab in missing:
                content = board + '\n' + (STARTER / (tab['key'] + '.html')).read_text()
                self._store_page(agent, tab['key'], tab['name'], 'html', content, None, ..., 'team')
        if existing is None:
            # Install the whole file only if another writer has not set the layout.
            with NamedTemporaryFile(dir=folder) as temporary:
                temporary.write((json.dumps(layout, indent=2) + '\n').encode())
                temporary.flush()
                try:
                    os.link(temporary.name, path)
                except FileExistsError:
                    pass

    def team_share(self, room_id: str, data: dict) -> dict:
        """Share an agent of this Mac with a space. The next pass writes its `bot` entry and its space pages."""
        from .service_base import ServiceError
        from .team_sync import INACTIVE, TEAM_EVENT
        space = self._team_space(room_id)
        if space['state'] != ACTIVE:
            raise ServiceError(409, INACTIVE[space['state']])
        bot_id = data.get('bot_id')
        if not unicode_text(bot_id) or not 0 < len(bot_id) <= MAX_BOT_ID:
            raise ServiceError(400, 'Choose an agent of this Mac.')
        with self.transaction():
            agent = self._team_agent(bot_id)
            if agent is None or agent.get('_deleted'):
                raise ServiceError(404, 'This agent is no longer on this Mac.')
            if agent.get('archived'):
                raise ServiceError(409, 'The agent is archived. Restore it, then add it to the company.')
            space = self.team_store.room(room_id)
            if space is None:
                raise ServiceError(404, 'This Mac is not in this company.')
            if (space['layout_agent'] == '' and not self.team_store.shared(bot_id)
                    and not self.team_store.layout_owned_elsewhere(room_id, bot_id)):
                self._start_space_pages(agent)
                self.team_store.update_room(room_id, layout_agent=bot_id)
            if self.team_store.share(room_id, bot_id, token_hex(16)):
                self._event(TEAM_EVENT, {'team': room_id})
        self.team_wake()
        return self._team_answer(room_id)

    def team_unshare(self, room_id: str, bot_id: str) -> dict:
        """Stop sharing an agent of this Mac with a space. The next pass replaces its entries with `delete` entries."""
        from .team_sync import TEAM_EVENT
        self._team_space(room_id)
        with self.transaction():
            if self.team_store.unshare(room_id, bot_id):
                self._event(TEAM_EVENT, {'team': room_id})
        self.team_wake()
        return self._team_answer(room_id)

    def _team_agent(self, bot_id: str) -> dict | None:
        row = self.db.execute('SELECT data FROM bots WHERE id=?', (bot_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def _team_live_agents(self, room_id: str) -> dict[str, tuple[str, dict]]:
        """The agents that this Mac shares with a space and that exist and are not archived, each with the entry ID of
        its `bot` entry. The caller holds the service lock."""
        live = {}
        for bot_id, entry in self.team_store.shares(room_id).items():
            agent = self._team_agent(bot_id)
            if agent and not agent.get('archived') and not agent.get('_deleted'):
                live[bot_id] = entry, agent
        return live

    def _team_agents(self, space: dict, members: list[dict]) -> list[dict]:
        """The agents of the space, for GET /v1/team/rooms. The caller holds the service lock.

        As in the Library, an agent shows only while the space is active and its member is in the member list. An agent of
        another Mac has the ID of its space agent in GET /v1/documents. An agent of this Mac also has its `bot_id`, and
        its profile comes from the agent of this Mac, so a change shows before the next pass writes it.
        """
        if space['state'] != ACTIVE:
            return []
        names = {member['member']: member['name'] for member in members}
        agents = [dict(id=team_id(space['room'], row['entry']), name=row['name'], avatar=row['avatar'], color=row['color'],
                     member=row['member'], member_name=names[row['member']], this_mac=False, open=bool(row['open']))
                for row in self.team_store.bots(space['room']) if row['member'] in names]
        if space['member'] in names:
            for bot_id, (entry, agent) in self._team_live_agents(space['room']).items():
                fields = bot_entry(agent)
                agents.append(dict(id=team_id(space['room'], entry), name=fields['name'], avatar=fields['avatar'],
                                 color=fields['color'], member=space['member'], member_name=names[space['member']],
                                 this_mac=True, bot_id=bot_id, open=agent.get('chat') is True))
        # The agents follow the order of the members, then their names.
        order = {member: index for index, member in enumerate(names)}
        return sorted(agents, key=lambda agent: (order[agent['member']], agent['name'], agent['id']))

    def _team_publish(self, room_id: str) -> None:
        """Make the log of the space equal to what this Mac shares. The caller holds the lock of the space.

        A write that the relay refuses for the entry itself, for example a page over the limit of a body or the
        limit of kept entries, does not stop the other writes. The Mac keeps the refusal in memory until the form of
        the entry changes, and the sync state of the space shows it. A failure of the relay or of the helper stops the
        pass of the space, as a read does.
        """
        with self.lock:
            space = self.team_store.room(room_id)
            if space is None or space['state'] != ACTIVE:
                return
            steps, added, gone = self._team_steps(space)
            # Most passes change no entry ID, so they open no write transaction.
            if added or gone:
                with self.transaction():
                    for page_id, entry in added.items():
                        self.team_store.add_page_entry(room_id, page_id, entry)
                    for page_id in gone:
                        self.team_store.drop_page_entry(room_id, page_id)
        refusals = self._team_refusals.setdefault(room_id, {})
        forms = {entry: form for entry, form, _, _ in steps}
        for entry in [entry for entry, refusal in refusals.items() if forms.get(entry) != refusal['form']]:
            del refusals[entry]
        for entry, form, label, source in steps:
            if entry in refusals:
                continue
            fields = self._team_fields(form, source)
            if fields is None:
                continue
            problem = payload_problem(fields)
            try:
                if problem is None:
                    self._team_write(space, entry, form[0] != 'delete', fields)
            except TeamRelayError as error:
                # 507 says that the kept entries are full. That holds until this Mac deletes some, so it is no
                # temporary failure here.
                if error.status in (401, 404) or (error.temporary and error.status != 507):
                    raise
                problem = f'The relay refused the entry with status {error.status}.'
            if problem:
                refusals[entry] = dict(label, entry=entry, kind=form[0], form=form, reason=problem)
                log.warning('coconut.team_log room %s: this Mac did not write the %s entry %s. %s', room_id[:8],
                            form[0], entry, problem)
        # The pages that a member marked public (public_pages.py).
        self._team_public(room_id)

    def _team_steps(self, space: dict) -> tuple[list[tuple], dict[str, str], list[str]]:
        """The writes that make the log equal to what this Mac shares, each as (entry ID, form, label, source). Also
        the new entry IDs of pages, and the pages whose entry ID has no more use.

        The form is what tells whether the entry of the log is current: the profile of an agent, or the agent and the
        version of a page. A save of a page always gives a new version. The caller holds the service lock.
        """
        from .documents import expired
        room_id = space['room']
        live = self._team_live_agents(room_id)
        shares = {bot_id: entry for bot_id, (entry, _) in live.items()}
        agents = {bot_id: agent for bot_id, (_, agent) in live.items()}
        current = self._now()
        store = self._pages
        pages = store.all()
        # The entries of an agent with a page that Coconuts cannot read now stay in this pass (FilePages.all).
        kept = {shares[bot_id] for bot_id in getattr(store, 'failed', ()) if bot_id in shares}
        documents = [page for page in pages if page['bot_id'] in agents and page.get('audience') == 'team'
                     and not expired(page, current)]
        entries = self.team_store.page_entries(room_id)
        added = {page['id']: token_hex(16) for page in documents if page['id'] not in entries}
        written = self.team_store.written(room_id, space['member'])
        # A page that is gone, and whose entry the log no longer has, needs its entry ID no more.
        present = {page['id'] for page in pages}
        gone = [page_id for page_id, entry in entries.items() if entry not in written
                and page_id not in present]
        entries.update(added)
        wanted = {}
        for bot_id, agent in agents.items():
            fields = bot_entry(agent, open=agent.get('chat') is True)
            wanted[shares[bot_id]] = (('bot', fields['name'], fields['avatar'], fields['color'], 'open' in fields,
                                       'direct' in fields), {'bot_id': bot_id}, fields)
        for page in documents:
            wanted[entries[page['id']]] = (('page', shares[page['bot_id']], page['version']),
                                               {'document': page['id'], 'key': page['key']}, page)
        steps = [(entry, ('delete',), {}, {'kind': 'delete'}) for entry, form in written.items()
                 if entry not in wanted and entry not in kept and not (form[0] == 'page' and form[1] in kept)]
        steps += [(entry, form, label, source) for entry, (form, label, source) in wanted.items()
                  if written.get(entry) != form]
        return steps, added, gone

    def _team_fields(self, form: tuple, source: dict) -> dict | None:
        """The fields of one write. A page reads the content of its version now, and gets None when that version
        is gone: the page changed after the steps, and the next pass writes the new version."""
        if form[0] != 'page':
            return source
        with self.lock:
            content = self._pages.content(source)
        return page_entry(source, content, form[1]) if content is not None else None
