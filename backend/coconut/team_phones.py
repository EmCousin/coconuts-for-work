"""The phones of the members of a space on this Mac (docs/team-log.md, "Phones of a Mac with no person").

A member of a space can have no Mac of their own. With the setting `team-phones`, a file in the data folder, the
service (service.py) pairs a phone of such a member and serves it on the tunnel listener, so the member
writes to the agents of this Mac in a private chat. Without the setting, nothing of this module runs, and the store has
none of its tables. `coconuts settings phones on|off` of the Mac app writes and removes the file.

- The operator makes a pairing code for a named member of a space of this Mac (`phone_pairing`, the command
  `--team-only --pair --tunnel --member <name> [--team <team>]`). A new name makes the member: a member ID of 64
  random hex characters, in `team_phones` with the space and the name, and the name in `team_names`, as for a member
  of the log. A second phone of the member pairs with the member ID in place of the name (phone_pairing).
- A phone pairs with the code through the tunnel (pairing.py). Its row in `devices` keeps the member of the code
  (`member`). A device without a member of `team_phones` gets 401 on each route.
- The chat of a phone member with an agent is the direct chat of today: rows of `team_directs` with `member` the member
  ID and `bot` the `bot` entry of the agent. A message of the member starts the same trigger and the same turn as a
  `direct` entry of a member with a Mac (team_turns.py), with the session `<bot>:team:<room>:direct:<member>`. The rows
  never go into the log: the other members and their Macs do not see that the chat exists.
- Each route reads and writes only the chat of the member of the device. A route names the agent, never the member.

A question of an agent for the member is a GitHub issue (docs/issues.md), as for each member: the phone has no question
of its own. The pages of the agents are in team_phone_pages.py.

A chat has conversations, as a chat with an agent of another Mac (team_directs.py): the routes take `thread`, and
`GET .../threads` and `PUT .../threads/<id>` list and archive them. The turn of a message in a conversation has the
session `...:direct:<member>:<thread>`. An app without conversations sends and reads without `thread`, so it sees each
message of the chat in one list. The first message of a new conversation may name a project of the space (`project`,
space_settings.py): the conversation is in it from then on, and `GET .../threads` names it.

While a turn of an agent for the member waits or runs, the chat has `typing` (_phone_typing). The member reacts on a
message of its chat (_phone_react). Photos and files are in team_phone_files.py, notifications in team_phone_push.py.
The group chats of phone members, with or without an agent, are in team_groups.py.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from secrets import token_hex
from uuid import UUID

from .agent_chats import TITLE_SETTINGS, chat_title, model_title
from .pairing import SCHEMA as PAIRING_SCHEMA, device_for_token, issue_pairing_code, migrate_device_peers, pair_device
from .service_base import TEAM_MODE, ServiceError, digest, folder_mode, instant, now
from .team_directs import BOT_SILENT, CHOOSE_PAGE, MAIN, NO_THREAD, thread_field
from .team_phone_admin import relay_full
from .team_messages import GONE_MESSAGE, MAX_PAGE, PAGE, PREVIEW, message_text, query_number
from .team_pages import team_id, team_ids
from .team_relay import MAX_NUMBER, number
from .team_store import (ACTIVE, DIRECT_FIELDS, MAX_TEXT, OWN_BOT_DIRECT, REACTIONS, THREAD_OF, THREAD_READ,
                         TeamStore, entry_id, same_name)
from .team_turns import ADAPTER_SECONDS, NOT_SAID, SAID, START_SECONDS, TURN_SECONDS, reply_entry

# The setting: the phones of the members are on while this file is in the data folder. server.main reads it, and the
# Mac app reads it for the relay login item (TeamPhones in mac/Sources/CoconutKit/InstallMode.swift).
SETTING = 'team-phones'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS team_phones (room TEXT NOT NULL, member TEXT NOT NULL, name TEXT NOT NULL,
    created_at TEXT NOT NULL, PRIMARY KEY (room, member));
'''
NO_ROUTE = 'This route was not found.'
NO_TEAM = 'This phone is not in this company.'
NOT_ACTIVE = 'This company is not active on this Mac now.'
NO_PROJECT = 'A new chat may start in a project of this company: name one of its projects, or none.'
# The messages of one conversation of a chat (`thread`, an empty text for the original one).
IN_THREAD = f"AND COALESCE({THREAD_OF}, '')=?"
# The newest replies of a conversation that a turn of GET .../usage can name (usage.CHAT_TURNS turns, each a few).
USAGE_REPLIES = 2000
# A long poll waits at most this long. The socket of a request closes after 35 seconds (server.py).
WAIT_SECONDS = 25
# The calls of /v1/decide that one member can make in a minute: each call costs the Mac owner a model call.
DECIDE_PER_MINUTE = 30
MEMBER_ID = re.compile('[0-9a-f]{64}')


def checked_key(repeat: str) -> None:
    """Answer 400 for an Idempotency-Key that is given and is no UUID."""
    if repeat:
        try:
            UUID(repeat)
        except ValueError:
            raise ServiceError(400, 'Supply a UUID in Idempotency-Key.') from None


def phones_on(data_dir) -> bool:
    """True when the phones of the members are on in this data folder."""
    return (Path(data_dir).expanduser() / SETTING).is_file()


def migrate(db) -> None:
    """The tables of the phones: the devices and their codes (pairing.py), each with the member of a phone, and
    `team_phones`. Only the service with the setting, and its operator command, call this. One write
    transaction holds from the checks to the changes, so the service and the command never both add a column. The
    caller holds no transaction."""
    db.execute('BEGIN IMMEDIATE')
    try:
        for statement in (PAIRING_SCHEMA + SCHEMA).split(';'):
            if statement.strip():
                db.execute(statement)
        migrate_device_peers(db)
        # The model title of a conversation of a phone member (_phone_model_title), and its project (_phone_send).
        for table, column in (('devices', 'member'), ('pairing', 'member'), ('team_phones', 'of'),
                              ('team_direct_threads', 'title'), ('team_direct_threads', 'project')):
            if column not in {row[1] for row in db.execute(f'PRAGMA table_info({table})')}:
                db.execute(f'ALTER TABLE {table} ADD COLUMN {column} TEXT')
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise


def phone_pairing(data_dir, name: str, team: str | None = None, lifetime: int = 600,
                  of: str | None = None, *, local_browser: bool = False) -> tuple[str, int, str | None]:
    """The operator command: a version 2 pairing secret for the phone of a member of a space of this Mac, its expiry
    in Unix seconds, and a line for the operator or None. `team` is the space ID or the name of the space; without it,
    this Mac must have one active space. The store keeps only the hash of the secret.

    The rule of the identity (docs/team-log.md, "Phones of a Mac with no person"):
    - A new name makes a new member, with a new member ID.
    - A name of a phone member of the space is refused, and the refusal gives the member ID. The member ID in place of
      the name pairs one more phone of that member, so only an explicit ID reads an existing chat.
    - A name of a member of the log (a member with a Mac of their own) makes a new member with the same name. The
      chat of the phone starts empty, and the old direct chat stays on that Mac. The agent gets one note
      (team_phone_people.py).
    - `of`, the member ID of a member of the log, links a new member to that person: the phone is that person in the
      list of the space, with one row in place of two. Only the operator makes a link, never a name."""
    from .team import checked_name
    given = name.strip().lower() if isinstance(name, str) and MEMBER_ID.fullmatch(name.strip().lower()) else None
    name = name if given else checked_name(name, 'the name of the member', person=True)
    if not phones_on(data_dir):
        raise ServiceError(409, 'The phones of the members are off on this Mac. Run coconuts settings phones on.')
    path = Path(data_dir).expanduser() / 'coconut.sqlite3'
    if not path.is_file():
        raise ServiceError(409, 'Start the Coconuts service once in this data folder first.')
    with closing(sqlite3.connect(path, timeout=10, isolation_level=None)) as db:
        if folder_mode(db) != TEAM_MODE:
            raise ServiceError(409, 'This data folder belongs to an old full Coconuts install, so it pairs no phone.')
        # migrate holds a transaction of its own, so the tables come first.
        migrate(db)
        db.execute('BEGIN IMMEDIATE')
        try:
            # A member ID names its space.
            home = given and db.execute('SELECT room FROM team_phones WHERE member=?', (given,)).fetchone()
            spaces = [row for row in db.execute('SELECT room, name, member, relay FROM team_rooms WHERE state=?',
                                                (ACTIVE,))
                       if (team is None or team == row[0] or same_name(team, row[1]))
                       and (not given or home and home[0] == row[0])]
            if given and not spaces:
                raise ServiceError(409, 'No phone member of an active company of this Mac has this member ID. Run '
                                        'coconuts member.')
            if len(spaces) != 1:
                raise ServiceError(409, 'This Mac has more than one active company. Name one of them.' if spaces
                                   else 'This Mac has no active company.' if team is None
                                   else 'This Mac has no active company with this ID or name.')
            space, _, owner, relay = spaces[0]
            if not relay and not local_browser:
                raise ServiceError(409, 'A local company can be opened in the browser on this computer.')
            phones = db.execute('SELECT member, name FROM team_phones WHERE room=?', (space,)).fetchall()
            note = None
            if given:
                if of:
                    raise ServiceError(409, 'Link only a new member: give a name, not a member ID, with --of.')
                member = given
            else:
                found = [row for row in phones if same_name(row[1], name)]
                if found:
                    raise ServiceError(409, f'A phone member of this company has the name {found[0][1]}: member ID '
                                            f'{found[0][0]}. To pair one more phone of that member, give this member ID '
                                            'in place of the name. For another person, choose another name.')
                # Open with a link (docs/team-log.md, known limits): a failed close, a quote of a copy.
                linked = of and db.execute('SELECT name FROM team_members WHERE room=? AND member=? AND member!=? '
                                           'AND bot_only=0', (space, of, owner)).fetchone()
                if of and not linked:
                    raise ServiceError(409, 'No member of this company with a Mac has the member ID of --of.')
                member = token_hex(32)
                db.execute('INSERT INTO team_phones (room, member, name, created_at, of) VALUES (?, ?, ?, ?, ?)',
                           (space, member, name, now(), of))
                note = linked and (f'This phone of {name} is linked to {linked[0]}, a member of this company with a Mac: '
                                   f'it shows once in the list, as {linked[0]}.')
                # The turn and the quoted context take the name of the person from team_names, as for a member of
                # the log. The entry is the member ID: no entry of the log has 64 characters.
                db.execute("INSERT OR REPLACE INTO team_names (room, entry, member, kind, name) "
                           "VALUES (?, ?, ?, 'member', ?)", (space, member, member, name))
            full = relay_full(db, path.parent) if relay else None
            if full:
                raise ServiceError(409, full)
            code, expires = issue_pairing_code(db, lifetime, tunnel=True)
            db.execute('UPDATE pairing SET member=? WHERE hash=?', (member, digest(code)))
            db.execute('COMMIT')
        except BaseException:
            db.execute('ROLLBACK')
            raise
    return code, expires, note


def page_thread(room: str, member: str, share: str, page: str) -> str:
    """The ID of the conversation of a member about a page (its `page` entry) with the agent of the `bot` entry."""
    return digest(f'{room}:{member}:{share}:page:{page}')[:32]


class TeamPhones:
    """The phone side of Service. TeamTurns calls `_team_person` and `_team_request_at`, so a message of a
    phone member starts a turn as a `direct` entry does. Without the setting, each method answers for the log only."""

    team_phones = False

    def _init_team_phones(self, phones: bool) -> None:
        self.team_phones = phones
        if not phones:
            return
        migrate(self.db)
        self.team_store.phones = True
        # The changes that a phone asks for (GET /v1/updates) live in memory: the number of the last change of each
        # member and of each space. The numbers start at the clock of the start in milliseconds, so they grow across a
        # restart, and each phone reads its chats again after a restart.
        self._phones_changes = threading.Condition()
        self._phones_number = self._phones_start = int(time.time() * 1000)
        self._phones_changed: dict[tuple[str, str], int] = {}
        # The text so far of the message that an agent writes now, by the run of its turn (_team_draft). Only memory
        # has it, under `_phones_changes`.
        self._phones_drafts: dict[tuple, dict] = {}
        self._phones_decides: dict[str, list[float]] = {}
        # One title call at a time for the service (_phone_model_title). A busy call keeps the first-line title.
        self._phones_titling = threading.Lock()

    # What TeamTurns asks

    def _team_person(self, space: str, member: str) -> dict | None:
        """The member of the log, or the phone member of this Mac, with its name. The caller holds the service lock."""
        person = self.team_store.member(space, member)
        if person is None and self.team_phones:
            row = self.db.execute('SELECT member, name FROM team_phones WHERE room=? AND member=?',
                                  (space, member)).fetchone()
            person = {'member': row[0], 'name': row[1]} if row else None
        return person

    def _team_request_at(self, space: str, entry: str) -> int | None:
        """The time of a request in milliseconds: the `at` of its entry of the log, or the time of the message of a
        phone member. The caller holds the service lock."""
        found = self.team_store.entry(space, entry)
        if found is not None or not self.team_phones:
            return found and found['at']
        row = self.db.execute('''SELECT d.created_at FROM team_directs d JOIN team_phones p ON p.room=d.room
            AND p.member=d.member AND p.member=d.writer WHERE d.room=? AND d.entry=?''', (space, entry)).fetchone()
        moment = instant(row[0]) if row else None
        return int(moment.timestamp() * 1000) if moment else None

    def _team_say(self, room, bot, trigger, part, text, request=True, direct=None, thread=None) -> str:
        """A message of an agent in the chat of a phone member goes into `team_directs` of this Mac only. Each other
        direct message goes into the log (TeamTurns._team_say). The checks are those of the log: the agent still answers there,
        and the request still stands."""
        with self.lock:
            phone = direct is not None and self._phone_space_of(direct) == room
        if not phone:
            return super()._team_say(room, bot, trigger, part, text, request, direct, thread)
        entry = reply_entry(room, trigger, bot, part)
        with self.transaction():
            if self.db.execute('SELECT 1 FROM team_directs WHERE room=? AND entry=?', (room, entry)).fetchone():
                return SAID
            share = self._team_share(room, bot, trigger if request else None, direct)
            if share is None:
                return NOT_SAID
            self._phone_write(room, entry, self.team_store.room(room)['member'], direct, share, text, thread=thread)
        return SAID

    def _team_draft(self, turn: dict, text: str) -> None:
        """Keep the text that the agent writes now for the phone of the member of the turn, and wake the phones that
        ask for drafts (_phone_updates). An empty text, the complete message (_phone_write) and the end of the turn
        (TeamTurns._team_turn) remove it. A draft has the checks of a message: the agent still answers there, and the
        request still stands."""
        room, member, thread = turn['room'], turn.get('direct'), turn.get('thread')
        if not self.team_phones or member is None:
            return
        share = None
        if text.strip():
            with self.lock:
                if self._phone_space_of(member) == room:
                    share = self._team_share(room, turn['bot'], turn['entry'], member)
        with self._phones_changes:
            kept = self._phones_drafts.pop(turn['run'], None)
            if share is not None:
                self._phones_drafts[turn['run']] = {
                    'member': member, 'room': room, 'bot': team_id(room, share), 'thread': thread or MAIN,
                    'text': text[:MAX_TEXT], 'created_at': kept['created_at'] if kept else now()}
            elif kept is None:
                return
            self._phones_number += 1
            self._phones_changed['draft', member] = self._phones_number
            self._phones_changes.notify_all()

    # The routes of a phone

    def phone_pair(self, data: dict, peer: str) -> dict:
        """POST /v1/pair through the tunnel, with a code of `phone_pairing`. The device keeps the member of the code."""
        def bind(device_id):
            # A device of this Mac always has a member: a code without one (coconuts member pair <code>) pairs nothing.
            member = self.db.execute('''SELECT p.member, r.relay FROM pairing p
                JOIN team_phones m ON m.member=p.member JOIN team_rooms r ON r.room=m.room WHERE p.hash=?''',
                                     (digest(str(data['code'])),)).fetchone()
            if member is None:
                raise ServiceError(409, 'This code names no member of a company. Ask the owner of the Mac to pair your '
                                        'phone with coconuts member pair <code> <member>.')
            # A code for a local company is issued only to its browser and needs no relay slot.
            if member[1] and relay_full(self.db, self.root, peer):
                raise ServiceError(409, 'This Mac has no room for one more phone. Ask its owner to remove a phone.')
            self.db.execute('UPDATE devices SET member=? WHERE id=?', (member[0], device_id))
            # The limit of pair_device counts failed attempts only here: each member of a space pairs at the same time.
            # Its attempt is the newest row, in this transaction.
            self.db.execute('DELETE FROM pair_attempts WHERE rowid=(SELECT MAX(rowid) FROM pair_attempts)')
        with self.transaction():
            result = pair_device(self.db, data, bind, peer)
        if isinstance(result, ServiceError):
            raise result
        return result

    def phone_member(self, token: str, peer: str) -> tuple[str, str]:
        """The space and the member of the device of a token, or 401."""
        with self.lock:
            device = device_for_token(self.db, token, peer)
            row = self.db.execute('''SELECT p.room, p.member FROM devices d JOIN team_phones p ON p.member=d.member
                WHERE d.id=?''', (device,)).fetchone()
        if row is None:
            raise ServiceError(401, 'Pair this phone with the Mac to continue.')
        return row[0], row[1]

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        """One route of the phone of a member. `place` is the space and the member of the device (phone_member)."""
        space, member = place
        parts = path.strip('/').split('/')
        if (method, path) == ('GET', '/v1/state'):
            with self._phones_changes:
                cursor = self._phones_cursor(space, member)
            # A phone of a member has no agent or task of this Mac: only its chats with the agents of the space. A
            # question for the member is a GitHub issue, so a phone has no decisions.
            with self.lock:
                row = self.team_store.room(space)
            # `has` and `space_name` tell the app what this space has and the name that it shows (Service.has).
            # `decisions` stays as an empty list because an app before 2026-12-10 merges it with no check; the app of
            # today reads none of it (docs/exact.md).
            return {'server_time': now(), 'cursor': cursor, 'model': None, 'bots': [], 'messages': [], 'tasks': [],
                    'decisions': [], 'artifacts': [], 'has': self.has,
                    'space_name': row['name'] if row and row['state'] == ACTIVE else ''}
        if (method, path) == ('GET', '/v1/updates'):
            return self._phone_updates(space, member, data)
        if (method, path) == ('POST', '/v1/decide'):
            # The context comes from the phone, so the call reads nothing of another member (decide.py). The Mac pays
            # for the call only while the space is active, as for a send.
            from .decide import decide
            stamp = time.monotonic()
            with self.lock:
                calls = [at for at in self._phones_decides.get(member, ()) if stamp - at < 60]
                if len(calls) >= DECIDE_PER_MINUTE:
                    raise ServiceError(429, 'Too many requests. Wait one minute.')
                self._phones_decides[member] = calls + [stamp]
                row = self.team_store.room(space)
            if row is None or row['state'] != ACTIVE:
                raise ServiceError(409, NOT_ACTIVE)
            return decide(self, data, member)
        if (method, path) == ('GET', '/v1/team/rooms'):
            with self.lock:
                row = self.team_store.room(space)
                return {'rooms': [self._phone_space(row, member)] if row else []}
        if method == 'GET' and len(parts) == 5 and parts[:3] == ['v1', 'team', 'rooms'] and parts[4] == 'spend':
            if parts[3] != space:
                raise ServiceError(404, NO_TEAM)
            return self._phone_spend(space, member, data)
        pages = self._phone_pages(space, member, method, parts, data, repeat)
        if pages is not None:
            return pages
        if len(parts) < 7 or parts[:3] != ['v1', 'team', 'rooms'] or parts[4] != 'directs':
            self.refuse()
        if parts[3] != space:
            raise ServiceError(404, NO_TEAM)
        share, rest = self._phone_share(space, parts[5]), parts[6:]
        if (method, rest) == ('GET', ['messages']):
            return self._phone_messages(space, member, share, data)
        if (method, rest) == ('POST', ['messages']):
            return self._phone_send(space, member, share, data, repeat)
        if (method, rest) == ('POST', ['read']):
            return self._phone_read(space, member, share, data)
        if (method, rest) == ('GET', ['threads']):
            return self._phone_threads(space, member, share, data.get('archived') == 'include')
        if (method, rest) == ('GET', ['usage']):
            return self._phone_usage(space, member, share, data)
        if method == 'PUT' and len(rest) == 2 and rest[0] == 'threads':
            return self._phone_archive(space, member, share, rest[1], data, repeat)
        if method == 'PUT' and len(rest) == 3 and rest[0] == 'messages' and rest[2] == 'reaction':
            return self._phone_replay(member, repeat, method, path, data,
                                      lambda: self._phone_react(space, member, share, rest[1], data))
        raise ServiceError(404, NO_ROUTE)

    # Steps

    def _phone_space_of(self, member: str) -> str | None:
        if not self.team_phones:
            return None
        row = self.db.execute('SELECT room FROM team_phones WHERE member=?', (member,)).fetchone()
        return row[0] if row else None

    def _phone_share(self, space: str, value: str) -> str:
        """The entry ID of the `bot` entry of an agent of this Mac that a space agent ID names, while the phone sees the
        agent (_phone_names). Another value answers 404."""
        ids = team_ids(value)
        with self.lock:
            row = self.team_store.room(space)
            names = self._phone_names(row) if row else {}
        if ids is None or ids[0] != space or ids[1] not in names:
            raise ServiceError(404, 'This agent is not in this company.')
        return ids[1]

    def _phone_names(self, space: dict) -> dict[str, str]:
        """The names of the agents of this Mac that a phone of the space sees, by the entry ID of their `bot` entry:
        each agent that is shared with the space and whose name the store showed once (team_names). A chat shows only
        the messages of such an agent (OWN_BOT_DIRECT), so the list, a read and a send take the same agents. The
        caller holds the service lock."""
        names = dict(self.db.execute("SELECT entry, name FROM team_names WHERE room=? AND kind='bot' AND member=?",
                                     (space['room'], space['member'])).fetchall())
        return {share: names[share] for share in self.team_store.shares(space['room']).values() if share in names}

    def _phone_rows(self, space: str, member: str, share: str, where: str = '', values: tuple = (),
                    limit: int = PAGE) -> list[dict]:
        """The messages of the chat of the member with the agent, newest first. The caller holds the service lock."""
        return self.team_store._rows(DIRECT_FIELDS, TeamStore._direct_sql(
            f'd.member=? AND d.bot=? {where} ORDER BY d.first DESC LIMIT ?', OWN_BOT_DIRECT),
                                     (space, member, share, *values, limit))

    def _phone_read_position(self, space: str, member: str, share: str, thread: str = '') -> int:
        """The read position of the member in a conversation of the chat: its row in team_direct_threads, which has one
        row for each member. The caller holds the service lock."""
        row = self.db.execute('SELECT read FROM team_direct_threads WHERE room=? AND member=? AND bot=? AND thread=?',
                              (space, member, share, thread)).fetchone()
        return row[0] if row else 0

    def _phone_unread(self, space: str, member: str, share: str, thread: str | None = None) -> int:
        """The messages of the agent after the read position of their conversation: in the chat, or in `thread`."""
        where, values = ('', ()) if thread is None else (IN_THREAD, (thread,))
        return self.db.execute(f'''SELECT COUNT(*) FROM (SELECT 1 FROM team_directs d WHERE d.room=? AND d.member=?
            AND d.bot=? AND d.writer!=? AND d.ask IS NULL AND d.first>{THREAD_READ} {where} LIMIT 99)''',
                               (space, member, share, member, *values)).fetchone()[0]

    def _phone_space(self, space: dict, member: str) -> dict:
        """The space as the app of the phone reads it (GET /v1/team/rooms with `X-Coconut-Team: direct`): the agents of
        this Mac that answer there, each as an agent of another Mac that takes direct messages, and the chats of the
        member with them. The caller holds the service lock."""
        names = self._phone_names(space)
        answering = {share for _, share in self.team_store.answering(space['room']) if share in names}
        agents = [{'id': team_id(space['room'], share), 'name': names[share], 'direct': True,
                 'this_mac': False} for share in sorted(answering, key=lambda share: names[share])]
        chats = []
        for share in names:
            rows = self._phone_rows(space['room'], member, share, limit=1)
            if rows:
                last = rows[0]
                chats.append({'bot': team_id(space['room'], share), 'bot_name': last['bot_name'],
                              'member': space['member'], 'member_name': None,
                              'unread': self._phone_unread(space['room'], member, share),
                              'last_message': {'first': last['first'], 'this_mac': last['writer'] == member,
                                               'text': last['text'][:PREVIEW], 'created_at': last['created_at']},
                              'typing': self._phone_typing(space['room'], member, share)})
        chats.sort(key=lambda chat: (chat['last_message']['created_at'], chat['bot']), reverse=True)
        # The other people of the space, by name, for a list a member picks another person from (docs/team-log.md): the members of the
        # log with a Mac and the other phone members, not the reader and not the member of the log that the reader is
        # linked to. A phone linked to a member of the log is that person: it shows once, as that member, while that member
        # is in the space.
        reader = (member, self._team_phone_of(space['room'], member))
        log = self.team_store.members(space['room'])
        here = {other['member'] for other in log}
        people = [{'member': other['member'], 'name': other['name'], 'bot_only': False, 'this_mac': False}
                  for other in (*log, *(p for p in self._team_phone_members(space['room'])
                                        if self._team_phone_of(space['room'], p['member']) not in here))
                  if not other['bot_only'] and other['direct'] and other['member'] not in reader]
        return {'room': space['room'], 'name': space['name'], 'state': space['state'], 'member': member,
                'member_name': (self._team_person(space['room'], member) or {}).get('name', ''), 'members': people,
                'bots': agents, 'directs': [], 'bot_directs': chats, 'chats': []}

    def _phone_typing(self, space: str, member: str, share: str, thread: str | None = None) -> int | None:
        """The typing sign of the agent in the chat, or in one conversation: the seconds that the newest turn of a
        message of the member can still last, while its trigger waits or runs (team_triggers), else None. A trigger
        starts its turn only while its message is under START_SECONDS old, and a turn ends after ADAPTER_SECONDS and
        TURN_SECONDS, so an older trigger shows nothing. TeamTurns._turns_run tells the phone at the end of each turn.
        The caller holds the service lock."""
        where, values = ('', ()) if thread is None else (IN_THREAD, (thread,))
        row = self.db.execute(f'''SELECT MAX(d.created_at) FROM team_triggers t JOIN team_directs d ON d.room=t.room
            AND d.entry=t.entry WHERE t.room=? AND d.member=? AND d.writer=? AND d.bot=? {where}''',
                              (space, member, member, share, *values)).fetchone()
        moment = instant(row[0]) if row[0] else None
        left = moment and moment.timestamp() + START_SECONDS + ADAPTER_SECONDS + TURN_SECONDS - self.team_store.clock()
        return math.ceil(left) if left and left > 0 else None

    def _phone_view(self, space: str, member: str, share: str, rows: list[dict], threads: bool = False) -> list[dict]:
        """The messages as the app gets them, with `thread` when the request names one. The views of a person's Mac
        (TeamDirects._team_direct_views) take the member of the phone as "this Mac", so `this_mac` is true for the
        messages of the member. A quote (`reply`) comes from the chat of the member, with the checks of a send: the
        agent of this Mac is not of `member`, so the views of a person's Mac find no quote. The caller holds the service
        lock."""
        views = self._team_direct_views(dict(self.team_store.room(space), member=member), member, share, rows, threads)
        answered = [row['reply_to'] for row in rows if row['reply_to']]
        quoted = {row['entry']: row for row in self._phone_rows(
            space, member, share, 'AND d.entry IN (SELECT value FROM json_each(?))', (json.dumps(answered),),
            len(answered))} if answered else {}
        for view in views:
            row = quoted.get(view['reply_to'])
            view['reply'] = row and {'id': row['entry'], 'this_mac': row['writer'] == member,
                                     'text': row['text'][:PREVIEW]}
        return views

    def _phone_messages(self, space: str, member: str, share: str, data: dict) -> dict:
        before = query_number(data, 'before', None, 1, MAX_NUMBER, 'Use a whole number for before.')
        limit = query_number(data, 'limit', PAGE, 1, MAX_PAGE, f'Ask for 1 to {MAX_PAGE} messages.')
        with self.lock:
            thread = self._phone_thread(space, member, share, data.get('thread'))
            where, values = ('', ()) if thread is None else (IN_THREAD, (thread,))
            rows = self._phone_rows(space, member, share, f'AND d.first<? {where}', (before or 2 ** 62, *values),
                                    limit + 1)
            messages = self._phone_view(space, member, share, rows[:limit], thread is not None)
        return {'room': space, 'bot': team_id(space, share), **thread_field(thread), 'messages': messages,
                'before': rows[limit - 1]['first'] if len(rows) > limit else None}

    def _phone_usage(self, space: str, member: str, share: str, data: dict) -> dict:
        """GET .../usage: what the conversation `thread` of the chat cost (usage.chat_costs), so the app shows the cost
        under each reply and of the whole conversation. Without `thread` it is the original conversation. The numbers
        are those of the turns of the agent for this member in this conversation: its session is of this chat alone
        (team_turns.chat_id), so the answer has nothing of another member."""
        from .team_turns import chat_id
        from .usage import chat_costs, runs_of_chat
        with self.lock:
            thread = self._phone_thread(space, member, share, data.get('thread'))
            bot = next((bot for bot, entry in self.team_store.shares(space).items() if entry == share), None)
            rows = self._phone_rows(space, member, share, f'AND d.writer!=? {IN_THREAD}', (member, thread or ''),
                                    USAGE_REPLIES)
            runs = runs_of_chat(self.db, chat_id(space, bot, member, thread)) if bot else []
        replies = [(row['entry'], moment.timestamp()) for row in rows for moment in [instant(row['created_at'])]
                   if moment]
        return {'room': space, 'bot': team_id(space, share), **thread_field(thread),
                **chat_costs(runs, replies, self.root)}

    def _phone_send(self, space: str, member: str, share: str, data: dict, repeat: str) -> dict:
        """A message of the member to the agent, and its trigger. With an `Idempotency-Key`, the entry ID comes from
        the space, the member and the key, so a repeat finds the first write. A key of another message (other text,
        reply or agent) answers 409, as in Team.team_request. `thread` names the conversation (`main`, `new` or one of
        the chat). A message about a page (`about_document_id`, the ID of a space page of the agent) goes to the
        conversation of that page (_phone_about). A message with `thread` `new` may name `project`, the ID of a project
        of the space (space_settings.py): the new conversation is in that project."""
        # With files (team_phone_files.py), the text can be empty.
        files = data.get('files')
        text = '' if files and not str(data.get('text') or '').strip() else message_text(data.get('text'))
        reply_to = data.get('reply_to')
        if reply_to is not None and not entry_id(reply_to):
            raise ServiceError(400, GONE_MESSAGE)
        checked_key(repeat)
        page = team_ids(data.get('about_document_id'))
        if data.get('about_document_id') is not None and (page is None or page[0] != space):
            raise ServiceError(400, 'Name one page of this chat that the message is about.')
        about = page and page[1]
        project = data.get('project')
        if project is not None and (data.get('thread') != 'new' or about
                                    or project not in [p['id'] for p in self.space_projects(space)]):
            raise ServiceError(400, NO_PROJECT)
        entry = digest(f'{space}:phone:{member}:{repeat}')[:32] if repeat else token_hex(16)
        named, asked = False, data.get('thread')
        with self.transaction():
            first = self.db.execute('''SELECT member, writer, bot, text, reply_to, page, thread FROM team_directs
                WHERE room=? AND entry=?''', (space, entry)).fetchone()
            # A repeat names the conversation of the first write, or `new` for a conversation that it started. A
            # message about a page can have gone to the conversation of that page in place of the one that it named.
            if first is not None and (tuple(first[:6]) != (member, member, share, text, reply_to, about)
                                      or not self._phone_files_same(member, entry, files)
                                      or asked not in (None, first[6] or MAIN)
                                      and not (asked == 'new' and first[6] == entry) and not about):
                raise ServiceError(409, 'This idempotency key belongs to a different request.')
            if first is None:
                room_row = self.team_store.room(space)
                if room_row is None or room_row['state'] != ACTIVE:
                    raise ServiceError(409, NOT_ACTIVE)
                agents = [agent for agent, entry_of in self.team_store.answering(space) if entry_of == share]
                if not agents:
                    raise ServiceError(409, BOT_SILENT)
                if reply_to is not None and not self._phone_rows(space, member, share, 'AND d.entry=?', (reply_to,)):
                    raise ServiceError(409, 'The message that you answer is no longer in the chat.')
                thread = self._phone_about(space, member, share, agents, about) if about else None
                if thread is None:
                    thread = self._phone_thread(space, member, share, asked, entry)
                if thread and thread == entry:
                    self.db.execute('''INSERT INTO team_direct_threads (room, member, bot, thread, title, project)
                        VALUES (?, ?, ?, ?, ?, ?)''', (space, member, share, thread, chat_title(text) or None, project))
                    named = chat_title(text) and os.path.lexists(self.root / TITLE_SETTINGS)
                self._phone_write(space, entry, member, member, share, text, reply_to, thread or None, page=about)
                self._phone_files_bind(space, member, entry, files)
                for agent in agents:
                    self.team_store._queue(space, agent, entry)
                # A turn that the full queue skipped gets no title call either.
                named = named and self.db.execute('SELECT 1 FROM team_triggers WHERE room=? AND entry=?',
                                                  (space, entry)).fetchone() is not None
            rows = self._phone_rows(space, member, share, 'AND d.entry=?', (entry,))
            message = self._phone_view(space, member, share, rows, asked is not None)[0]
        self._team_turns_due()
        if named and self._phones_titling.acquire(blocking=False):
            try:
                threading.Thread(target=self._phone_model_title, args=(space, member, share, entry, text),
                                 name='chat-title', daemon=True).start()
            except RuntimeError:
                self._phones_titling.release()
        return {'room': space, 'bot': team_id(space, share), **({} if asked is None else thread_field(
            rows[0]['thread'] or '')), 'message': message}

    def _phone_model_title(self, space: str, member: str, share: str, thread: str, text: str) -> None:
        """The model title of a new conversation (agent_chats.model_title), kept in team_direct_threads. The caller
        holds `_phones_titling`, and this call lets it go."""
        try:
            title = model_title(self, text, member)
            if title and title != chat_title(text):
                with self.transaction():
                    self.db.execute('''UPDATE team_direct_threads SET title=? WHERE room=? AND member=? AND bot=?
                        AND thread=? AND title=?''', (title, space, member, share, thread, chat_title(text)))
                self._phones_tell(member)
        except sqlite3.Error:
            pass  # The service closed while the model answered.
        finally:
            self._phones_titling.release()

    def _phone_read(self, space: str, member: str, share: str, data: dict) -> dict:
        """Move the read position of the member in a conversation of the chat to `first`: only forward, and never past
        its newest message. Without `thread`, an app without conversations read the whole chat, so each one moves."""
        first = data.get('first')
        if not number(first):
            raise ServiceError(400, 'Give the first of the newest message that the person read.')
        with self.transaction():
            asked = self._phone_thread(space, member, share, data.get('thread'))
            each = [asked] if asked is not None else [t for t, _ in self.team_store.direct_threads(space, member, share)]
            for thread in each:
                rows = self._phone_rows(space, member, share, IN_THREAD, (thread,), 1)
                position = min(first, rows[0]['first'] if rows else 0)
                if position > self._phone_read_position(space, member, share, thread):
                    self.db.execute('''INSERT INTO team_direct_threads (room, member, bot, thread, read)
                        VALUES (?, ?, ?, ?, ?) ON CONFLICT (room, member, bot, thread) DO UPDATE SET read=excluded.read''',
                                    (space, member, share, thread, position))
                    self._phones_tell(member)
            # Without `thread`, the position of the whole chat: the furthest one of its conversations.
            return {'room': space, 'bot': team_id(space, share), **thread_field(asked),
                    'read': max(self._phone_read_position(space, member, share, thread) for thread in each),
                    'unread': self._phone_unread(space, member, share, asked)}

    def _phone_thread(self, space: str, member: str, share: str, value, new: str | None = None) -> str | None:
        """The conversation that a route names: None without it, an empty text for
        `main`, `new` for the new message of a send, or a conversation of the chat. The caller holds the service lock."""
        if value is None or value == 'new' and new:
            return value and new
        if value != MAIN and not (entry_id(value) and self.db.execute(
                'SELECT 1 FROM team_direct_threads WHERE room=? AND member=? AND bot=? AND thread=?',
                (space, member, share, value)).fetchone()):
            raise ServiceError(404, NO_THREAD)
        return '' if value == MAIN else value

    def _phone_about(self, space: str, member: str, share: str, agents: list[str], entry: str) -> str:
        """The conversation of a message about a space page of the agent of the chat (`entry`): one conversation for
        each page and member, with the title of the page. The caller holds the transaction."""
        from .documents import expired
        page = next((page for page, of in self.team_store.page_entries(space).items() if of == entry), None)
        page = self._pages.get(page) if page else None
        # Only a space page: a page that its agent made private keeps its entry ID (TeamPages._team_publish).
        if (page is None or page.get('bot_id') not in agents or page.get('audience') != 'team'
                or expired(page, self._now())):
            raise ServiceError(409, CHOOSE_PAGE)
        thread = page_thread(space, member, share, entry)
        self.db.execute('''INSERT OR IGNORE INTO team_direct_threads (room, member, bot, thread, title)
            VALUES (?, ?, ?, ?, ?)''', (space, member, share, thread, chat_title(page['title']) or None))
        return thread

    def _phone_threads(self, space: str, member: str, share: str, archived_too: bool = False) -> dict:
        """GET .../threads: the conversations of the chat, newest first, each with `typing` (_phone_typing). The title
        is the one in team_direct_threads: the first line of the first message, the model title (_phone_model_title) or
        the title of the page (_phone_about). The original conversation has none. With
        `?archived=include` (`archived_too`), the conversations that the member deleted come too, each with
        `archived: true`, for the Deleted chats of Settings. `changed` differs whenever a message of the conversation
        differs (a new row of any kind, an edit, a removal, a move to another conversation) or a reaction on one does, so
        the app reads the messages of only the conversations that changed (_phone_changed). A conversation in a project
        of the space has `project`, its ID and name; one whose project the space no longer has is in none."""
        items = []
        projects = {project['id']: project for project in self.space_projects(space)}
        with self.lock:
            titles, project_of = {}, {}
            for thread, title, project in self.db.execute('''SELECT thread, title, project FROM team_direct_threads
                    WHERE room=? AND member=? AND bot=?''', (space, member, share)):
                titles[thread], project_of[thread] = title, projects.get(project)
            changed = self._phone_changed(space, member, share)
            for thread, archived in self.team_store.direct_threads(space, member, share):
                rows = self._phone_rows(space, member, share, IN_THREAD, (thread,))
                gone = bool(rows) and archived is not None and rows[0]['first'] <= archived
                if not rows or gone and not archived_too:
                    continue
                last = rows[0]
                items.append({'id': thread or MAIN, 'title': titles.get(thread) or None,
                              'unread': self._phone_unread(space, member, share, thread),
                              'typing': self._phone_typing(space, member, share, thread),
                              'last_message': {'first': last['first'], 'this_mac': last['writer'] == member,
                                               'text': last['text'][:PREVIEW], 'created_at': last['created_at']},
                              'changed': changed.get(thread or '', ''),
                              **({'project': dict(project_of[thread])} if project_of.get(thread) else {}),
                              **({'archived': True} if gone else {})})
        items.sort(key=lambda item: item['last_message']['first'], reverse=True)
        return {'room': space, 'bot': team_id(space, share), 'threads': items}

    def _phone_changed(self, space: str, member: str, share: str) -> dict[str, str]:
        """The `changed` value of each conversation of the chat, by its thread ('' for the original one): a short hash
        of the count, the newest `first` and the newest `updated_at` of its rows, and of each reaction row on them (a
        reaction of a phone changes its row in place, and its removal keeps the row with an empty emoji). One query
        reads the rows of all conversations and one their reactions. The caller holds the service lock."""
        parts: dict[str, list[str]] = {}
        for thread, count, first, updated in self.db.execute(f'''SELECT COALESCE({THREAD_OF}, ''), COUNT(*),
                MAX(d.first), MAX(d.updated_at) FROM team_directs d WHERE d.room=? AND d.member=? AND d.bot=?
                GROUP BY 1''', (space, member, share)):
            parts.setdefault(thread, []).append(f'{count}:{first}:{updated}')
        for thread, entry, emoji, seq in self.db.execute(f'''SELECT COALESCE({THREAD_OF}, ''), r.entry, r.emoji,
                r.seq FROM team_reactions r JOIN team_directs d ON d.room=r.room AND d.entry=r.message
                WHERE r.room=? AND r.peer IS ? AND r.bot IS ? AND d.member=? AND d.bot=? ORDER BY r.entry''',
                                                       (space, member, share, member, share)):
            parts.setdefault(thread, []).append(f'{entry}:{emoji}:{seq}')
        return {thread: digest('|'.join(values))[:16] for thread, values in parts.items()}

    def _phone_archive(self, space: str, member: str, share: str, thread: str, data: dict, repeat: str = '') -> dict:
        """PUT .../threads/<id> with `{archived}`: hide a conversation up to its newest message, or show it again. A
        repeat with the same Idempotency-Key gets the answer of the first request and writes nothing (as
        Team.team_request), so it neither hides a reply that came in between nor undoes a later change. The service
        lock holds from the look-up of the key to its save, so two requests with one key cannot both write."""
        from .team import clock
        if type(data.get('archived')) is not bool:
            raise ServiceError(400, 'Supply true or false for archived.')
        slot, request = (f'phone:{member}', repeat), (space, share, thread, data['archived'])
        with self.transaction():
            with self._team_replies_lock:
                kept = self._team_replies.get(slot) if repeat else None
            if kept is not None:
                if kept['fingerprint'] != request:
                    raise ServiceError(409, 'This idempotency key belongs to a different request.')
                return dict(kept['answer'])
            thread = self._phone_thread(space, member, share, thread)
            rows = self._phone_rows(space, member, share, IN_THREAD, (thread,), 1)
            self.db.execute('''INSERT INTO team_direct_threads (room, member, bot, thread, archived) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (room, member, bot, thread) DO UPDATE SET archived=excluded.archived''',
                            (space, member, share, thread, rows[0]['first'] if data['archived'] and rows else None))
            self._phones_tell(member)
            answer = {'room': space, 'bot': team_id(space, share), 'thread': thread or MAIN, 'archived': data['archived']}
            if repeat:
                with self._team_replies_lock:
                    self._team_replies[slot] = {'fingerprint': request, 'answer': answer, 'at': clock(),
                                                'stored': True}
                    self._team_prune_replies()
        return dict(answer)

    def _phone_replay(self, member: str, repeat: str, method: str, path: str, data: dict, write):
        """Run `write` once for each Idempotency-Key of the member, with the fingerprint of Team.team_request (the
        method, the path and the body, keys sorted): a repeat of the same request gets the first answer and writes
        nothing, and another request with the key answers 409. A key that is no UUID answers 400. The service lock
        holds from the look-up of the key to its save, so two requests with one key cannot both write."""
        from .team import clock
        checked_key(repeat)
        if not repeat:
            return write()
        fingerprint = hashlib.sha256(json.dumps([method, path, data], sort_keys=True).encode()).hexdigest()
        slot = (f'phone:{member}', repeat)
        with self.lock:
            with self._team_replies_lock:
                kept = self._team_replies.get(slot)
            if kept is not None:
                if kept['fingerprint'] != fingerprint:
                    raise ServiceError(409, 'This idempotency key belongs to a different request.')
                return copy.deepcopy(kept['answer'])
            answer = write()
            with self._team_replies_lock:
                self._team_replies[slot] = {'fingerprint': fingerprint, 'answer': copy.deepcopy(answer), 'at': clock(),
                                            'stored': True}
                self._team_prune_replies()
        return answer

    def _phone_react(self, space: str, member: str, share: str, entry: str, data: dict) -> dict:
        """PUT .../messages/<entry>/reaction with `{emoji}`: the one reaction of the member on a message of its chat, or
        an empty emoji to take it back (docs/team-log.md, "Reactions"). The row is in `team_reactions` of this Mac, with
        `peer` the member and `bot` the agent, as the views read it (TeamDirects._team_direct_views). No entry of the log
        has it, so no other Mac sees it, and its ID starts with `phone-`, which no entry ID has (entry_id), so no write of
        the log replaces or deletes it (TeamStore._show_reaction). The same emoji again writes nothing. A reaction starts
        no turn and notifies nothing."""
        emoji = data.get('emoji')
        if emoji != '' and emoji not in REACTIONS:
            raise ServiceError(400, 'Choose one of these reactions: ' + ' '.join(REACTIONS) + '.')
        with self.transaction():
            row = self.team_store.room(space)
            if row is None or row['state'] != ACTIVE:
                raise ServiceError(409, NOT_ACTIVE)
            rows = self._phone_rows(space, member, share, 'AND d.entry=?', (entry,)) if entry_id(entry) else []
            if not rows:
                raise ServiceError(404, GONE_MESSAGE)
            if self.team_store.own_reaction(space, entry, member, member, share) != emoji:
                self.db.execute('''INSERT INTO team_reactions (room, entry, message, member, emoji, seq, peer, bot)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?) ON CONFLICT (room, entry) DO UPDATE SET emoji=excluded.emoji''',
                                (space, 'phone-' + digest(f'{space}:phone-reaction:{member}:{entry}')[:32], entry,
                                 member, emoji,
                                 member, share))
                self._phones_tell(member)
            message = self._phone_view(space, member, share, rows)[0]
        return {'room': space, 'bot': team_id(space, share), 'message': message}

    def _phone_write(self, room: str, entry: str, writer: str, member: str, share: str, text: str,
                     reply_to: str | None = None, thread: str | None = None, page: str | None = None) -> None:
        """One row of the chat of a phone member, after the newest one. A message about a page has its entry in
        `page`. The columns `ask` and `answer` stay for the rows of an older version: this Mac writes neither. The
        caller holds the transaction."""
        first = self.db.execute('''SELECT COALESCE(MAX(first), 0) + 1 FROM team_directs WHERE room=? AND member=?
            AND bot=?''', (room, member, share)).fetchone()[0]
        at = now()
        self.db.execute('''INSERT INTO team_directs (room, entry, first, writer, member, text, reply_to, created_at,
            updated_at, edited, bot, thread, ask, answer, page) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)''',
                        (room, entry, first, writer, member, text, reply_to, at, at, share, thread, None, None, page))
        if writer != member:
            # The message of the agent is complete: its draft goes, and the same change tells the phone both.
            with self._phones_changes:
                place = member, team_id(room, share), thread or MAIN
                for run in [run for run, kept in self._phones_drafts.items()
                            if (kept['member'], kept['bot'], kept['thread']) == place]:
                    del self._phones_drafts[run]
        self._phones_tell(member)

    def _phones_tell(self, member: str | None = None, room: str | None = None) -> None:
        """Note a change for the phones of a member, or of each member of a space, and wake the long polls."""
        if not self.team_phones:
            return
        with self._phones_changes:
            self._phones_number += 1
            self._phones_changed[('member', member) if member else ('room', room)] = self._phones_number
            self._phones_changes.notify_all()

    def _phones_cursor(self, space: str, member: str) -> int:
        """The cursor of a phone: the number of the last change that its member sees, in its chats or its space. A
        change of another member or space never moves it. The caller holds `_phones_changes`."""
        return max(self._phones_start, self._phones_changed.get(('member', member), 0),
                   self._phones_changed.get(('room', space), 0))

    def _phone_updates(self, space: str, member: str, data: dict) -> dict:
        """GET /v1/updates?after=<cursor>&wait=<seconds>: the cursor of the phone (_phones_cursor), and `team_changed`
        when it is not `after`: a chat of the member or its space changed. The app then reads the spaces again
        (exact/app.ts). It waits up to `wait` seconds for a change. A cursor from before a restart is not the cursor
        of now, so the app reads its chats again.

        With `drafts=1` the answer has `drafts` too: the text so far of each message that an agent writes now for the
        member (_team_draft), each with `room`, `bot`, `thread`, `text` and `created_at`. A change of a draft then moves
        the cursor and ends the wait, without `team_changed`. An app that does not ask gets no draft and no wake for
        one: a draft is never a message, and each complete message comes as before."""
        try:
            after, wait = int(data.get('after', '0')), float(data.get('wait', '0'))
        except ValueError:
            raise ServiceError(400, 'after and wait must contain numbers.')
        deadline = time.monotonic() + min(max(wait, 0), WAIT_SECONDS)
        drafts = data.get('drafts') == '1'

        def cursors() -> tuple[int, int]:
            chats = self._phones_cursor(space, member)
            return chats, max(chats, self._phones_changed.get(('draft', member), 0)) if drafts else chats
        with self._phones_changes:
            while cursors()[1] == after and time.monotonic() < deadline:
                self._phones_changes.wait(deadline - time.monotonic())
            chats, cursor = cursors()
            page = {'after': after, 'cursor': cursor, 'server_time': now()}
            # A cursor that a draft moved is past the last change of the chats: then only a newer change counts.
            if cursor != after and (chats > after or cursor < after):
                page['team_changed'] = True
            if drafts:
                page['drafts'] = [{name: kept[name] for name in ('room', 'bot', 'thread', 'text', 'created_at')}
                                  for kept in self._phones_drafts.values() if kept['member'] == member]
        return page
