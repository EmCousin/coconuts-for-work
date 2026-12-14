"""The group chats of the phone members of a space on this Mac (docs/team-log.md, "Group chats of phone members").

A group chat is a chat of chosen phone members of one space, with or without an agent of this Mac. It runs only with the
setting `team-phones` (team_phones.py), and only on this Mac: no row goes into the log, so the other Macs do not see that
the chat exists.

- `team_groups` keeps the chat: its ID, its name, the member that made it (`creator`) and `bot`, the entry ID of the
  `bot` entry of its agent, or null for a chat of people only.
- `team_group_members` keeps its members, each with a read position (`read`).
- `team_group_messages` keeps its messages. `writer` is the member ID of the person who wrote it, or an empty text for
  the agent.

Only the creator renames the chat and adds or removes members. A removed member no longer sees the chat. Each member
sees one list of messages, and each message names its writer. The read position and the unread count are of each member.

With an agent, each message of a member starts one turn of the agent (team_turns.py), in one session for the whole
chat: the chat ID `<bot>:team:<room>:group:<group>` (team_turns.chat_id). The turn names the writer, and it gets the
private folder of the writer only (team_turns.member_rules). Without an agent, a message starts nothing.

The turns reuse the path of a direct chat. There the group ID stands in the place of the person (`direct` of a turn): an
ID of 32 hex characters, where a member ID has 64. So each hook of this class first asks whether `direct` is a group.

A message notifies the phones of each member but the writer (team_phone_push.py), with the item `group:<group>` in the
place of the `bot` entry. A group chat takes no photo and no file yet.

No log line of this module has the text of a message or a name.
"""
from __future__ import annotations

import logging
import math
import re
from secrets import token_hex

from .push_relay import agent_text, body_text, notification_text
from .service_base import ServiceError, digest, instant, now
from .team_messages import GONE_MESSAGE, MAX_PAGE, PAGE, PREVIEW, message_text, query_number
from .team_pages import team_id
from .team_phone_push import SETTLE
from .team_phones import NO_ROUTE, NO_TEAM, NOT_ACTIVE, checked_key
from .team_relay import MAX_NUMBER, number
from .team_store import ACTIVE, REACTIONS, entry_id, reaction_views, unicode_text
from .team_turns import (ADAPTER_SECONDS, AGAIN, CONTEXT_MESSAGES, NOT_SAID, SAID, START_SECONDS, TURN_SECONDS,
                         chat_id, member_rules, quoted, reply_entry)

log = logging.getLogger(__name__)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS team_groups (room TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL,
    creator TEXT NOT NULL, bot TEXT, created_at TEXT NOT NULL, PRIMARY KEY (room, id));
CREATE TABLE IF NOT EXISTS team_group_members (room TEXT NOT NULL, grp TEXT NOT NULL, member TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, grp, member));
CREATE TABLE IF NOT EXISTS team_group_messages (room TEXT NOT NULL, grp TEXT NOT NULL, entry TEXT NOT NULL,
    first INTEGER NOT NULL, writer TEXT NOT NULL, text TEXT NOT NULL, reply_to TEXT, created_at TEXT NOT NULL,
    PRIMARY KEY (room, entry));
CREATE INDEX IF NOT EXISTS team_group_messages_chat ON team_group_messages (room, grp, first);
'''
TABLES = ('team_groups', 'team_group_members', 'team_group_messages')
GROUP_ID = re.compile('[0-9a-f]{32}')
MAX_NAME = 80
# The most members of one chat, with its creator.
MAX_MEMBERS = 64
# The item of a notification of a group chat, in the place of the `bot` entry of a direct chat (TeamPhonePush).
PUSH_MARK = 'group:'
NO_GROUP = 'This chat is not in this company, or you are not a member of it.'
ONLY_CREATOR = 'Only the member who made this chat changes its name and its members.'
# The rules of a turn in a group chat (the channel prompt of the harness). `name` wrote the message of the turn.
RULES_GROUP = ('You are in the group chat {group} of {team}, in Coconuts. Its members are: {members}. Each of '
               'them reads your reply. Each message starts with the name of the member who wrote it, and {name} wrote '
               'this one. Do not repeat here what a member wrote to you in a direct chat. Coconuts shows Markdown. When '
               'a member must choose or give a fact, open a GitHub issue and ask there: a ticked checkbox or a comment '
               'is the answer.')
# After the rule about the private folder of the writer (team_turns.RULES_MEMBER).
RULES_GROUP_FOLDER = ('That folder is private to {name}. The other members of this chat read your reply, so write here '
                      'nothing from it that {name} did not ask you to share.')
MESSAGE_FIELDS = ('entry', 'first', 'writer', 'text', 'reply_to', 'created_at')


def group_id(value) -> bool:
    return isinstance(value, str) and GROUP_ID.fullmatch(value) is not None


def chat_of(room: str, group: str) -> str:
    """The chat ID of a group chat in the Exact app (exact/app.ts), which `navigate` of a notification names."""
    return f'dm-g-{room}-{group}'


def remove_room(db, room: str) -> None:
    """Delete the group chats of a space that this Mac forgets (TeamStore.remove_room). The caller holds the
    transaction."""
    for table in TABLES:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            db.execute(f'DELETE FROM {table} WHERE room=?', (room,))


class TeamGroups:
    """The group chats of TeamPhones. Service has this class before TeamPhonePush."""

    def _init_team_phones(self, phones: bool) -> None:
        super()._init_team_phones(phones)
        if not phones:
            return
        with self.transaction():
            for statement in SCHEMA.split(';'):
                if statement.strip():
                    self.db.execute(statement)
        # The triggers of a group chat have a chat of their own from here on (TeamStore.trigger_chat).
        self.team_store.groups = True

    # The operator of the Mac

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        """The routes of the chats for a tool of this Mac, with the token of the bridge file (server.py), so the
        operator and an agent of the Mac can set up and use the chats of a company (`coconuts chat`). Only with the
        phones on.

        - `GET /v1/team/rooms/<room>/groups` lists the group chats of the company.
        - `POST .../groups` with `{name, creator, members, agent?}` makes one for a phone member, as that member would
          on the phone.
        - `PATCH .../groups` with `{chat, add?, remove?}` adds phone members to a group chat and removes members from
          it. `chat` is the ID of the chat, or a name that only one chat has.
        - `POST .../sends` with `{agent, text}` and `chat` or `member` writes a message of an agent of this Mac
          into a group chat of that agent, or into its direct chat with a phone member. No route writes a message in
          the name of a member: the words of a person are only theirs. (`.../messages` was the route of the chat of
          people, which is gone, and still answers an older tool so: team.GONE_PARTS.)"""
        parts = path.strip('/').split('/')[2:]
        if not self.team_phones or len(parts) != 3 or parts[0] != 'rooms' or (parts[2], method) not in (
                ('groups', 'GET'), ('groups', 'POST'), ('groups', 'PATCH'), ('sends', 'POST')):
            return super()._team_route(method, path, data)
        space = parts[1]
        if method == 'GET':
            with self.lock:
                self._group_active(space)
                rows = self.db.execute('SELECT id, creator FROM team_groups WHERE room=? ORDER BY created_at, id',
                                       (space,)).fetchall()
                return {'room': space, 'people': self._group_people(space, ''),
                        'groups': [self._group_view(space, self._group(space, group), creator)
                                   for group, creator in rows]}
        if parts[2] == 'sends':
            return self._tool_send(space, data)
        if method == 'PATCH':
            return self._tool_group_change(space, data)
        with self.lock:
            self._group_active(space)
            agents = {name: team_id(space, share) for share, name in self._phone_names(self.team_store.room(space)).items()}
        members = data.get('members')
        if not isinstance(members, list):
            raise ServiceError(400, 'Name the members of the chat as a list of member IDs or names.')
        agent = data.get('agent')
        if agent is not None:
            if not isinstance(agent, str):
                raise ServiceError(400, 'Name the agent of the chat by its name or its agent ID in the company.')
            # The name of an agent that the phones of the space see, or its space agent ID.
            agent = agents.get(agent, agent)
        with self.lock:
            creator = self._tool_person(space, data.get('creator'))
            chosen = [self._tool_person(space, member) for member in members]
        made = self._group_create(space, creator, dict(
            name=data.get('name'), members=chosen, **({} if agent is None else {'agent': agent})), '')
        return made

    def _tool_person(self, space: str, value) -> str:
        """A phone member of the company by member ID, or by a name that only one of them has. The caller holds the
        service lock."""
        found = [row['member'] for row in self._group_people(space, '')
                 if isinstance(value, str) and value.strip() in (row['member'], row['name'])]
        if len(found) != 1:
            raise ServiceError(409, f'{value!r} is not one phone member of this company. Give a member ID of '
                               '`people` of GET of this route. Nothing changed.')
        return found[0]

    def _tool_group(self, space: str, value) -> dict:
        """A group chat of the company by its ID, or by a name that only one of them has. The caller holds the
        service lock."""
        rows = self.db.execute('SELECT id, name FROM team_groups WHERE room=?', (space,)).fetchall()
        found = [group for group, name in rows if isinstance(value, str) and value.strip() in (group, name)]
        if len(found) != 1:
            raise ServiceError(409, f'{value!r} is not one group chat of this company. Give an ID of `groups` of GET '
                               'of this route. Nothing changed.')
        return self._group(space, found[0])

    def _tool_group_change(self, space: str, data: dict) -> dict:
        """PATCH .../groups of a tool with `{chat, add?, remove?}`: the operator adds phone members to a group chat
        and removes members from it. A new member starts with the chat read and sees its older messages, and a
        removed member no longer sees the chat, as with a change by the member who made it (_group_change). When the
        member who made the chat goes, the member who is in it the longest takes that place. The last member is
        never removed here: a chat without a member goes with its messages, and only that member decides that, by
        leaving on the phone."""
        add, remove = data.get('add') or [], data.get('remove') or []
        if not isinstance(add, list) or not isinstance(remove, list) or not (add or remove):
            raise ServiceError(400, 'Name the members to add or to remove as a list of member IDs or names.')
        with self.transaction():
            self._group_active(space)
            group = self._tool_group(space, data.get('chat'))
            before = list(self._group_members(space, group['id']))
            add = list(dict.fromkeys(self._tool_person(space, member) for member in add))
            remove = list(dict.fromkeys(self._tool_person(space, member) for member in remove))
            if set(add) & set(remove):
                raise ServiceError(400, 'A member is added or removed, not both. Nothing changed.')
            if any(member not in before for member in remove):
                raise ServiceError(409, 'A member that you remove is not in this chat. Nothing changed.')
            after = [member for member in before if member not in remove] + [m for m in add if m not in before]
            if not after:
                raise ServiceError(409, 'A chat keeps at least one member. The chat of the last member goes with its '
                                        'messages when that member leaves it on the phone. Nothing changed.')
            if len(after) > MAX_MEMBERS:
                raise ServiceError(400, f'A chat takes at most {MAX_MEMBERS} members.')
            newest = self.db.execute('SELECT COALESCE(MAX(first), 0) FROM team_group_messages WHERE room=? AND grp=?',
                                     (space, group['id'])).fetchone()[0]
            for member in remove:
                self.db.execute('DELETE FROM team_group_members WHERE room=? AND grp=? AND member=?',
                                (space, group['id'], member))
            for member in after:
                if member not in before:
                    # Also over the row of a member who left the company and came back.
                    self.db.execute('INSERT OR REPLACE INTO team_group_members (room, grp, member, read) VALUES '
                                    '(?, ?, ?, ?)', (space, group['id'], member, newest))
            self.db.execute('UPDATE team_groups SET creator=? WHERE room=? AND id=? AND creator NOT IN '
                            f'({", ".join("?" * len(after))})', (after[0], space, group['id'], *after))
            self._group_tell(space, group['id'], tuple(before))
            found = self._group(space, group['id'])
            return {'room': space, 'group': self._group_view(space, found, found['creator']),
                    'added': [member for member in add if member not in before], 'removed': remove}

    def _tool_send(self, space: str, data: dict) -> dict:
        """POST .../sends of a tool with `{agent, text}` and `chat` (a group chat) or `member` (a phone member):
        a message of an agent of this Mac, outside a turn. It takes the path of a send of the harness
        (Service.gateway_message), so the same checks hold: the agent answers in the company, a group chat is the
        chat of that agent, and the member is still there. The message starts no turn."""
        text, agent = message_text(data.get('text')), data.get('agent')
        if ('chat' in data) == ('member' in data):
            raise ServiceError(400, 'Name the group chat (chat) or the member of a direct chat (member), one of them.')
        with self.lock:
            self._group_active(space)
            shares = self.team_store.shares(space)
            names = self._phone_names(self.team_store.room(space))
            found = [bot for bot, share in shares.items() if isinstance(agent, str)
                     and agent.strip() in (names.get(share), team_id(space, share))]
            if len(found) != 1:
                raise ServiceError(409, f'{agent!r} is not one agent of this Mac that the phones of this company see. '
                                        'Nothing was sent.')
            bot, record = found[0], self._team_agent(found[0])
            answer = {'room': space, 'agent': names[shares[bot]]}
            if 'chat' in data:
                group = self._tool_group(space, data['chat'])
                if group['bot'] != shares[bot]:
                    raise ServiceError(409, f'{answer["agent"]} is not the agent of the chat {group["name"]}. A group '
                                            'chat shows the messages of its own agent only. Nothing was sent.')
                target = chat_id(space, bot, group['id'], group=group['id'])
                answer.update(group=group['id'], name=group['name'])
            else:
                member = self._tool_person(space, data['member'])
                target = chat_id(space, bot, member)
                answer.update(member=member)
        sent = self.gateway_message({'home': record['home'], 'chat_id': target, 'message_id': 'tool-' + token_hex(16),
                                     'kind': 'send', 'text': text})
        if not sent.get('recorded'):
            raise ServiceError(409, sent.get('reason') or 'The agent does not answer in this chat.')
        return dict(answer, sent=True)

    # Reads. The caller holds the service lock.

    def _group(self, space: str, group, member: str | None = None) -> dict | None:
        """The group chat of a space, or None. With `member`, only while that member is in it. When the member who
        made the chat is no longer a phone member of the space (`coconuts member remove`), the member who is in the chat
        the longest stands in its place."""
        if not self.team_phones or not group_id(group):
            return None
        row = self.db.execute('SELECT id, name, creator, bot, created_at FROM team_groups WHERE room=? AND id=?',
                              (space, group)).fetchone()
        members = list(self._group_members(space, group)) if row else []
        if row is None or member is not None and member not in members:
            return None
        found = dict(zip(('id', 'name', 'creator', 'bot', 'created_at'), row))
        if members and found['creator'] not in members:
            found['creator'] = members[0]
        return found

    def _group_members(self, space: str, group: str) -> dict[str, str]:
        """The members of a group chat that are still phone members of the space, each with its name, in the order in
        which they came."""
        return dict(self.db.execute('''SELECT p.member, p.name FROM team_group_members g JOIN team_phones p
            ON p.room=g.room AND p.member=g.member WHERE g.room=? AND g.grp=? ORDER BY g.rowid''',
                                    (space, group)).fetchall())

    def _group_rows(self, space: str, group: str, where: str = '', values: tuple = (), limit: int = PAGE) -> list[dict]:
        """The messages of a group chat, newest first."""
        return [dict(zip(MESSAGE_FIELDS, row)) for row in self.db.execute(
            f'''SELECT {", ".join(MESSAGE_FIELDS)} FROM team_group_messages WHERE room=? AND grp=? {where}
            ORDER BY first DESC LIMIT ?''', (space, group, *values, limit))]

    def _group_read_position(self, space: str, group: str, member: str) -> int:
        row = self.db.execute('SELECT read FROM team_group_members WHERE room=? AND grp=? AND member=?',
                              (space, group, member)).fetchone()
        return row[0] if row else 0

    def _group_unread(self, space: str, group: str, member: str) -> int:
        """The messages of the others after the read position of the member, at most 99."""
        return self.db.execute('''SELECT COUNT(*) FROM (SELECT 1 FROM team_group_messages WHERE room=? AND grp=?
            AND writer!=? AND first>? LIMIT 99)''', (space, group, member,
                                                      self._group_read_position(space, group, member))).fetchone()[0]

    def _group_typing(self, space: str, group: str) -> int | None:
        """The typing sign of the agent in a group chat: the seconds that the newest turn of a message of the chat can
        still last, while its trigger waits or runs, else None (as TeamPhones._phone_typing)."""
        row = self.db.execute('''SELECT MAX(m.created_at) FROM team_triggers t JOIN team_group_messages m
            ON m.room=t.room AND m.entry=t.entry WHERE t.room=? AND m.grp=?''', (space, group)).fetchone()
        moment = instant(row[0]) if row[0] else None
        left = moment and moment.timestamp() + START_SECONDS + ADAPTER_SECONDS + TURN_SECONDS - self.team_store.clock()
        return math.ceil(left) if left and left > 0 else None

    def _group_agent_name(self, space: str, share: str | None) -> str | None:
        """The name of the agent of a group chat, while a phone of the space sees that agent (_phone_names)."""
        row = self.team_store.room(space) if share else None
        return self._phone_names(row).get(share) if row else None

    def _group_view(self, space: str, group: dict, member: str) -> dict:
        """A group chat as the app gets it. `agent` is the space agent ID of its agent or null, `mine` is true for the
        member who made it, and `changed` differs whenever a message, a reaction, the name or a member does, so the app
        reads the messages of only the chats that changed."""
        members = self._group_members(space, group['id'])
        rows = self._group_rows(space, group['id'], limit=1)
        count = self.db.execute('SELECT COUNT(*) FROM team_group_messages WHERE room=? AND grp=?',
                                (space, group['id'])).fetchone()[0]
        reactions = self.db.execute('''SELECT entry, emoji FROM team_reactions WHERE room=? AND peer=? ORDER BY entry''',
                                    (space, group['id'])).fetchall()
        last = rows[0] if rows else None
        agent_name = self._group_agent_name(space, group['bot'])
        return {'id': group['id'], 'name': group['name'], 'creator': group['creator'], 'mine': group['creator'] == member,
                'agent': team_id(space, group['bot']) if group['bot'] else None, 'agent_name': agent_name,
                'members': [{'member': other, 'name': name, 'you': other == member} for other, name in members.items()],
                'unread': self._group_unread(space, group['id'], member),
                'typing': self._group_typing(space, group['id']) if group['bot'] else None,
                'last_message': last and {'first': last['first'], 'this_mac': last['writer'] == member,
                                          'writer_name': members.get(last['writer']) or agent_name,
                                          'text': last['text'][:PREVIEW], 'created_at': last['created_at']},
                'created_at': group['created_at'],
                'changed': digest(repr((group['name'], sorted(members), count, last and last['first'],
                                        [tuple(row) for row in reactions])))[:16]}

    def _group_views(self, space: str, member: str) -> list[dict]:
        """The group chats of a member, the one with the newest message or the newest start first."""
        rows = self.db.execute('''SELECT g.id FROM team_groups g JOIN team_group_members m ON m.room=g.room
            AND m.grp=g.id WHERE g.room=? AND m.member=?''', (space, member)).fetchall()
        views = [self._group_view(space, self._group(space, row[0]), member) for row in rows]
        views.sort(key=lambda view: ((view['last_message'] or view)['created_at'], view['id']), reverse=True)
        return views

    def _group_people(self, space: str, member: str) -> list[dict]:
        """The phone members of the space that the member can add to a group chat, by name."""
        return [{'member': row[0], 'name': row[1]} for row in self.db.execute(
            'SELECT member, name FROM team_phones WHERE room=? AND member!=? ORDER BY name COLLATE NOCASE, member',
            (space, member))]

    def _group_message_views(self, space: str, group: dict, member: str, rows: list[dict]) -> list[dict]:
        """The messages as the app gets them, with the fields of a message of a direct chat (TeamDirects) and two more:
        `writer`, the member ID of the person who wrote it or null for the agent, and `writer_name`. `this_mac` is true
        for the messages of the reader."""
        names = self._group_members(space, group['id'])
        agent_name = self._group_agent_name(space, group['bot'])
        answered = [row['reply_to'] for row in rows if row['reply_to']]
        quoted_rows = {row['entry']: row for row in self._group_rows(
            space, group['id'], f'AND entry IN ({", ".join("?" * len(answered))})', tuple(answered),
            len(answered))} if answered else {}
        reactions = self.team_store.reactions_of(space, [row['entry'] for row in rows], group['id'], group['bot'])

        def name(writer: str) -> str | None:
            # A member who left the chat or the space keeps the last name that the store has.
            return names.get(writer) or self.team_store.last_name(space, writer) if writer else agent_name

        def quote(entry):
            row = quoted_rows.get(entry)
            return row and {'id': row['entry'], 'this_mac': row['writer'] == member, 'writer_name': name(row['writer']),
                            'text': row['text'][:PREVIEW]}
        return [{'id': row['entry'], 'first': row['first'], 'this_mac': row['writer'] == member,
                 'writer': row['writer'] or None, 'writer_name': name(row['writer']), 'text': row['text'],
                 'reply_to': row['reply_to'], 'reply': quote(row['reply_to']),
                 'reactions': reaction_views(reactions.get(row['entry'], []), member), 'files': [],
                 'created_at': row['created_at'], 'edited_at': None} for row in rows]

    # Writes. The caller holds the transaction.

    def _group_write(self, space: str, group: str, entry: str, writer: str, text: str,
                     reply_to: str | None = None) -> None:
        """One message of a group chat, after the newest one. Each member but the writer gets a notification after
        SETTLE seconds, and the phones of each member read the chat again."""
        first = self.db.execute('SELECT COALESCE(MAX(first), 0) + 1 FROM team_group_messages WHERE room=? AND grp=?',
                                (space, group)).fetchone()[0]
        self.db.execute('''INSERT INTO team_group_messages (room, grp, entry, first, writer, text, reply_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)''', (space, group, entry, first, writer, text, reply_to, now()))
        if writer:
            # The writer read its own message.
            self.db.execute('UPDATE team_group_members SET read=? WHERE room=? AND grp=? AND member=? AND read=?',
                            (first, space, group, writer, first - 1))
        for member in self._group_members(space, group):
            if member != writer:
                self._push_later(SETTLE, space, member, PUSH_MARK + group, entry, None, 0)
        self._group_tell(space, group)

    def _group_tell(self, space: str, group: str, also: tuple = ()) -> None:
        """Note a change of a group chat for the phones of each of its members, and of the members in `also`."""
        for member in {*self._group_members(space, group), *also}:
            super()._phones_tell(member)

    def _phones_tell(self, member: str | None = None, room: str | None = None) -> None:
        # The end of a turn names the chat of the turn (TeamTurns._turns_run_one): a group ID in the place of the person.
        if member is not None and group_id(member) and self.team_phones:
            with self.lock:
                row = self.db.execute('SELECT room FROM team_groups WHERE id=?', (member,)).fetchone()
                if row:
                    self._group_tell(row[0], member)
            return
        super()._phones_tell(member, room)

    # The routes of a phone

    def _phone_space(self, space: dict, member: str) -> dict:
        """The room view of a phone also has `groups`, the group chats of the member, and `group_people`, the phone
        members that it can add to one. An app that reads neither shows no group chat."""
        view = super()._phone_space(space, member)
        view['groups'] = self._group_views(space['room'], member)
        view['group_people'] = self._group_people(space['room'], member)
        return view

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        parts = path.strip('/').split('/')
        if not self.team_phones or len(parts) < 5 or parts[:3] != ['v1', 'team', 'rooms'] or parts[4] != 'groups':
            return super().phone_request(method, path, data, place, repeat)
        space, member = place
        if parts[3] != space:
            raise ServiceError(404, NO_TEAM)
        rest = parts[5:]
        if not rest:
            if method == 'GET':
                with self.lock:
                    return {'room': space, 'groups': self._group_views(space, member),
                            'people': self._group_people(space, member)}
            if method == 'POST':
                return self._phone_replay(member, repeat, method, path, data,
                                          lambda: self._group_create(space, member, data, repeat))
            raise ServiceError(404, NO_ROUTE)
        group, rest = rest[0], rest[1:]
        if (method, rest) == ('GET', []):
            with self.lock:
                return {'room': space, 'group': self._group_view(space, self._group_of(space, group, member), member)}
        if (method, rest) == ('PATCH', []):
            return self._phone_replay(member, repeat, method, path, data,
                                      lambda: self._group_change(space, member, group, data))
        if (method, rest) == ('POST', ['leave']):
            return self._phone_replay(member, repeat, method, path, data,
                                      lambda: self._group_leave(space, member, group))
        if (method, rest) == ('GET', ['messages']):
            return self._group_messages(space, member, group, data)
        if (method, rest) == ('POST', ['messages']):
            return self._group_send(space, member, group, data, repeat)
        if (method, rest) == ('POST', ['read']):
            answer = self._group_read(space, member, group, data)
            # A read mark comes from the chat on the screen of this phone (TeamPhonePush.phone_request).
            self._push_viewing(getattr(place, 'device', ''), chat_of(space, group))
            return answer
        if (method, rest) == ('GET', ['usage']):
            return self._group_usage(space, member, group)
        if method == 'PUT' and len(rest) == 3 and rest[0] == 'messages' and rest[2] == 'reaction':
            return self._phone_replay(member, repeat, method, path, data,
                                      lambda: self._group_react(space, member, group, rest[1], data))
        raise ServiceError(404, NO_ROUTE)

    def _group_of(self, space: str, group: str, member: str) -> dict:
        """The group chat that a route names, for one of its members, or 404. The caller holds the service lock."""
        found = self._group(space, group, member)
        if found is None:
            raise ServiceError(404, NO_GROUP)
        return found

    def _group_active(self, space: str) -> None:
        row = self.team_store.room(space)
        if row is None or row['state'] != ACTIVE:
            raise ServiceError(409, NOT_ACTIVE)

    @staticmethod
    def _group_name(value) -> str:
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > MAX_NAME or not unicode_text(value) \
                or '\n' in value.strip():
            raise ServiceError(400, f'Give the chat a name of at most {MAX_NAME} characters.')
        return value.strip()

    def _group_chosen(self, space: str, member: str, value) -> list[str]:
        """The members that a request names, without the reader: each a phone member of the space. The caller holds the
        service lock."""
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ServiceError(400, 'Name the members of the chat as a list of member IDs.')
        chosen = [item for item in dict.fromkeys(value) if item != member]
        known = {row['member'] for row in self._group_people(space, member)}
        if any(item not in known for item in chosen):
            raise ServiceError(409, 'A member that you chose is not in this company.')
        if len(chosen) + 1 > MAX_MEMBERS:
            raise ServiceError(400, f'A chat takes at most {MAX_MEMBERS} members.')
        return chosen

    def _group_create(self, space: str, member: str, data: dict, repeat: str) -> dict:
        """POST .../groups with `{name, members, agent?}`: a new group chat of the member with the phone members of
        `members` (member IDs), and with the agent of the space agent ID `agent`, or with no agent."""
        name = self._group_name(data.get('name'))
        share = self._phone_share(space, data['agent']) if data.get('agent') is not None else None
        group = digest(f'{space}:group:{member}:{repeat}')[:32] if repeat else token_hex(16)
        with self.transaction():
            self._group_active(space)
            chosen = self._group_chosen(space, member, data.get('members'))
            if not chosen:
                raise ServiceError(400, 'Choose at least one other member.')
            if repeat and self._group(space, group, member):
                # The same key after a restart of the service: the chat that the first request made.
                return {'room': space, 'group': self._group_view(space, self._group(space, group), member)}
            self.db.execute('INSERT INTO team_groups (room, id, name, creator, bot, created_at) VALUES (?, ?, ?, ?, ?, ?)',
                            (space, group, name, member, share, now()))
            for other in (member, *chosen):
                self.db.execute('INSERT INTO team_group_members (room, grp, member) VALUES (?, ?, ?)',
                                (space, group, other))
            self._group_tell(space, group)
            return {'room': space, 'group': self._group_view(space, self._group(space, group), member)}

    def _group_change(self, space: str, member: str, group: str, data: dict) -> dict:
        """PATCH .../groups/<group> with `{name?, members?}`, only for the member who made the chat. `members` is the
        whole list after the change: a member that it lacks leaves the chat and no longer sees it, and a new member
        starts with the chat read, and sees its older messages too."""
        name = self._group_name(data['name']) if data.get('name') is not None else None
        with self.transaction():
            self._group_active(space)
            found = self._group_of(space, group, member)
            if found['creator'] != member:
                raise ServiceError(403, ONLY_CREATOR)
            if name is not None:
                self.db.execute('UPDATE team_groups SET name=? WHERE room=? AND id=?', (name, space, group))
            before = set(self._group_members(space, group))
            if data.get('members') is not None:
                after = {member, *self._group_chosen(space, member, data['members'])}
                newest = self.db.execute('SELECT COALESCE(MAX(first), 0) FROM team_group_messages WHERE room=? AND grp=?',
                                         (space, group)).fetchone()[0]
                # Also the row of a member who is no longer a phone member of the space.
                self.db.execute(f'''DELETE FROM team_group_members WHERE room=? AND grp=? AND member NOT IN
                    ({", ".join("?" * len(after))})''', (space, group, *after))
                for other in after - before:
                    self.db.execute('INSERT INTO team_group_members (room, grp, member, read) VALUES (?, ?, ?, ?)',
                                    (space, group, other, newest))
            self._group_tell(space, group, tuple(before))
            return {'room': space, 'group': self._group_view(space, self._group(space, group), member)}

    def _group_leave(self, space: str, member: str, group: str) -> dict:
        """POST .../groups/<group>/leave: the member leaves the chat. When the member made the chat, the member who is
        in it the longest takes that place. The chat of the last member goes, with its messages."""
        with self.transaction():
            self._group_of(space, group, member)
            self.db.execute('DELETE FROM team_group_members WHERE room=? AND grp=? AND member=?', (space, group, member))
            left = list(self._group_members(space, group))
            if not left:
                self.db.execute('DELETE FROM team_reactions WHERE room=? AND peer=?', (space, group))
                self.db.execute('DELETE FROM team_group_members WHERE room=? AND grp=?', (space, group))
                self.db.execute('DELETE FROM team_group_messages WHERE room=? AND grp=?', (space, group))
                self.db.execute('DELETE FROM team_groups WHERE room=? AND id=?', (space, group))
            else:
                self.db.execute('UPDATE team_groups SET creator=? WHERE room=? AND id=? AND creator=?',
                                (left[0], space, group, member))
            self._group_tell(space, group, (member,))
        return {'room': space, 'group': group, 'left': True}

    def _group_messages(self, space: str, member: str, group: str, data: dict) -> dict:
        before = query_number(data, 'before', None, 1, MAX_NUMBER, 'Use a whole number for before.')
        limit = query_number(data, 'limit', PAGE, 1, MAX_PAGE, f'Ask for 1 to {MAX_PAGE} messages.')
        with self.lock:
            found = self._group_of(space, group, member)
            rows = self._group_rows(space, group, 'AND first<?', (before or 2 ** 62,), limit + 1)
            messages = self._group_message_views(space, found, member, rows[:limit])
        return {'room': space, 'group': group, 'messages': messages,
                'before': rows[limit - 1]['first'] if len(rows) > limit else None}

    def _group_send(self, space: str, member: str, group: str, data: dict, repeat: str) -> dict:
        """POST .../groups/<group>/messages with `{text, reply_to?}`: a message of the member, and with an agent that
        answers in the space, its trigger. Without such an agent the message stays a message of people. The
        `Idempotency-Key` rule is that of a direct chat (TeamPhones._phone_send)."""
        text = message_text(data.get('text'))
        reply_to = data.get('reply_to')
        if reply_to is not None and not entry_id(reply_to):
            raise ServiceError(400, GONE_MESSAGE)
        if data.get('files'):
            raise ServiceError(409, 'A group chat takes no photo and no file yet.')
        checked_key(repeat)
        entry = digest(f'{space}:group-message:{member}:{repeat}')[:32] if repeat else token_hex(16)
        with self.transaction():
            found = self._group_of(space, group, member)
            first = self.db.execute('SELECT grp, writer, text, reply_to FROM team_group_messages WHERE room=? AND entry=?',
                                    (space, entry)).fetchone()
            if first is not None and tuple(first) != (group, member, text, reply_to):
                raise ServiceError(409, 'This idempotency key belongs to a different request.')
            if first is None:
                self._group_active(space)
                if reply_to is not None and not self._group_rows(space, group, 'AND entry=?', (reply_to,)):
                    raise ServiceError(409, 'The message that you answer is no longer in the chat.')
                self._group_write(space, group, entry, member, text, reply_to)
                for agent, share in self.team_store.answering(space):
                    if share == found['bot']:
                        self.team_store._queue(space, agent, entry)
            rows = self._group_rows(space, group, 'AND entry=?', (entry,))
            message = self._group_message_views(space, found, member, rows)[0]
        self._team_turns_due()
        return {'room': space, 'group': group, 'message': message}

    def _group_read(self, space: str, member: str, group: str, data: dict) -> dict:
        """POST .../groups/<group>/read with `{first}`: move the read position of the member, only forward and never
        past the newest message."""
        first = data.get('first')
        if not number(first):
            raise ServiceError(400, 'Give the first of the newest message that the person read.')
        with self.transaction():
            self._group_of(space, group, member)
            rows = self._group_rows(space, group, limit=1)
            position = min(first, rows[0]['first'] if rows else 0)
            if position > self._group_read_position(space, group, member):
                self.db.execute('UPDATE team_group_members SET read=? WHERE room=? AND grp=? AND member=?',
                                (position, space, group, member))
                super()._phones_tell(member)
            return {'room': space, 'group': group, 'read': self._group_read_position(space, group, member),
                    'unread': self._group_unread(space, group, member)}

    def _group_react(self, space: str, member: str, group: str, entry: str, data: dict) -> dict:
        """PUT .../groups/<group>/messages/<entry>/reaction with `{emoji}`: the one reaction of the member on a message
        of the chat, or an empty emoji to take it back. The row is in `team_reactions` of this Mac, with `peer` the
        group and `bot` its agent, and an ID that no entry of the log has (TeamPhones._phone_react). Each member sees
        it. A reaction starts no turn and notifies nothing."""
        emoji = data.get('emoji')
        if emoji != '' and emoji not in REACTIONS:
            raise ServiceError(400, 'Choose one of these reactions: ' + ' '.join(REACTIONS) + '.')
        with self.transaction():
            self._group_active(space)
            found = self._group_of(space, group, member)
            rows = self._group_rows(space, group, 'AND entry=?', (entry,)) if entry_id(entry) else []
            if not rows:
                raise ServiceError(404, GONE_MESSAGE)
            if self.team_store.own_reaction(space, entry, member, group, found['bot']) != emoji:
                self.db.execute('''INSERT INTO team_reactions (room, entry, message, member, emoji, seq, peer, bot)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?) ON CONFLICT (room, entry) DO UPDATE SET emoji=excluded.emoji''',
                                (space, 'phone-' + digest(f'{space}:group-reaction:{member}:{entry}')[:32], entry,
                                 member, emoji, group, found['bot']))
                self._group_tell(space, group)
            message = self._group_message_views(space, found, member, rows)[0]
        return {'room': space, 'group': group, 'message': message}

    def _group_usage(self, space: str, member: str, group: str) -> dict:
        """GET .../groups/<group>/usage: what the turns of the agent in the chat cost (usage.chat_costs), as GET
        .../directs/<agent>/usage. A chat without an agent has no turn."""
        from .usage import chat_costs, runs_of_chat
        with self.lock:
            found = self._group_of(space, group, member)
            bot = next((bot for bot, entry in self.team_store.shares(space).items() if entry == found['bot']), None)
            rows = self._group_rows(space, group, "AND writer=''", (), 2000)
            runs = runs_of_chat(self.db, chat_id(space, bot, group, group=group)) if bot else []
        replies = [(row['entry'], moment.timestamp()) for row in rows for moment in [instant(row['created_at'])]
                   if moment]
        return {'room': space, 'group': group, **chat_costs(runs, replies, self.root)}

    # What TeamTurns asks. `direct` is a group ID in the place of the person.

    def _team_request_at(self, space: str, entry: str) -> int | None:
        found = super()._team_request_at(space, entry)
        if found is not None or not self.team_phones:
            return found
        row = self.db.execute("SELECT created_at FROM team_group_messages WHERE room=? AND entry=? AND writer!=''",
                              (space, entry)).fetchone()
        moment = instant(row[0]) if row else None
        return int(moment.timestamp() * 1000) if moment else None

    def _team_trigger_place(self, space: str, trigger: str) -> tuple[str | None, str | None]:
        if self.team_phones:
            with self.lock:
                row = self.db.execute('SELECT grp FROM team_group_messages WHERE room=? AND entry=?',
                                      (space, trigger)).fetchone()
            if row:
                return row[0], None
        return super()._team_trigger_place(space, trigger)

    def _team_share(self, space: str, agent: str, trigger: str | None, direct: str | None = None) -> str | None:
        """For a group chat: the `bot` entry of the agent while it answers in the space and is the agent of the chat.
        With `trigger`, its message must still be in the chat, and its writer still a member of it."""
        group = self._group(space, direct) if direct is not None else None
        if group is None:
            return super()._team_share(space, agent, trigger, direct)
        room_row = self.team_store.room(space)
        share = dict(self.team_store.answering(space)).get(agent)
        if room_row is None or room_row['state'] != ACTIVE or share is None or share != group['bot']:
            return None
        if trigger is not None:
            row = self.db.execute('SELECT writer FROM team_group_messages WHERE room=? AND grp=? AND entry=?',
                                  (space, direct, trigger)).fetchone()
            if row is None or row[0] not in self._group_members(space, direct):
                return None
        return share

    def _team_say(self, room, bot, trigger, part, text, request=True, direct=None, thread=None) -> str:
        """A message of the agent in a group chat goes into `team_group_messages` of this Mac only, with the checks of
        a direct chat: the agent still answers there, and the request still stands."""
        with self.lock:
            group = self._group(room, direct) if direct is not None else None
        if group is None:
            return super()._team_say(room, bot, trigger, part, text, request, direct, thread)
        entry = reply_entry(room, trigger, bot, part)
        with self.transaction():
            if self.db.execute('SELECT 1 FROM team_group_messages WHERE room=? AND entry=?', (room, entry)).fetchone():
                return SAID
            if self._team_share(room, bot, trigger if request else None, direct) is None:
                return NOT_SAID
            self._group_write(room, direct, entry, '', text)
        return SAID

    def _team_take(self, space: str, agent: str, chat_key: str):
        """Begin the oldest trigger of the agent in a group chat (the chat `group:<group>` of TeamStore.trigger_chat),
        with the checks and the results of a direct chat (TeamTurns._team_take). The turn names the writer of the
        message, and has the private folder of that member only."""
        if not chat_key.startswith(PUSH_MARK):
            return super()._team_take(space, agent, chat_key)
        group_key = chat_key[len(PUSH_MARK):]
        with self.transaction():
            row = self.team_store.next_trigger(space, agent, chat_key)
            if row is None:
                return None
            room_row, group = self.team_store.room(space), self._group(space, group_key)
            rows = self._group_rows(space, group_key, 'AND entry=?', (row['entry'],)) if group else []
            request = rows[0] if rows else None
            record = self._team_agent(agent)
            members = self._group_members(space, group_key) if group else {}
            if (request is None or record is None or request['writer'] not in members
                    or self._team_share(space, agent, row['entry'], group_key) is None):
                # The message or the chat is gone, its writer left, or the agent no longer answers there.
                self.team_store.drop_trigger(row['number'])
                log.info('coconut.team_groups room %s: the entry %s no longer starts a turn of the bot %s.', space[:8],
                         row['entry'], agent)
                if group:
                    self._group_tell(space, group_key)
                return False
            name = members[request['writer']]
            at = self._team_request_at(space, row['entry'])
            if at is None or self.team_store.clock() * 1000 - at >= START_SECONDS * 1000:
                # The trigger waited in the queue past START_SECONDS.
                self.team_store.drop_trigger(row['number'])
                return {'late': True, 'room': space, 'bot': agent, 'entry': row['entry'], 'direct': group_key,
                        'thread': None, 'team': {'member_name': name}}
            self.team_store.start_trigger(row['number'])
            agent_name = self._group_agent_name(space, group['bot'])
            # The messages of the chat since the last message of the agent, before the trigger.
            last = self.db.execute("SELECT COALESCE(MAX(first), 0) FROM team_group_messages WHERE room=? AND grp=? "
                                   "AND writer='' AND first<?", (space, group_key, request['first'])).fetchone()[0]
            context = quoted([{'bot_name': None, 'member_name': members.get(other['writer']), 'text': other['text']}
                              for other in reversed(self._group_rows(
                                  space, group_key, 'AND first<? AND first>?', (request['first'], last),
                                  CONTEXT_MESSAGES))])
            answered = self._group_rows(space, group_key, 'AND entry=?', (request['reply_to'],)) \
                if request['reply_to'] else []
        # The member folder is a file system step, so it runs outside the lock.
        own_rules = member_rules(self.root, request['writer'], record['home'], True,
                                 shared=' ' + RULES_GROUP_FOLDER.format(name=name))
        rules = RULES_GROUP.format(group=group['name'], team=room_row['name'], name=name,
                                   members=', '.join([*members.values(), *([agent_name] if agent_name else [])]))
        team = {'member': request['writer'], 'member_name': name, 'context': context, 'rules': rules + own_rules}
        if answered:
            team['reply_to'] = {'id': answered[0]['entry'], 'text': answered[0]['text'],
                                'own': answered[0]['writer'] == ''}
        return {'number': row['number'], 'room': space, 'bot': agent, 'entry': row['entry'], 'home': record['home'],
                'text': (AGAIN + '\n\n' if row['runs'] else '') + f'{name}: {request["text"]}',
                'again': row['runs'] > 0, 'chat_name': f'{group["name"]} · {room_row["name"]}', 'direct': group_key,
                'group': group_key, 'thread': None, 'team': team, 'page': None}

    # Notifications (TeamPhonePush)

    def _push_badge(self, found: dict, member: str) -> int:
        return super()._push_badge(found, member) + sum(
            1 for view in self._group_views(found['room'], member) if view['unread'])

    def _push_item(self, space: str, member: str, share: str, entry: str) -> dict | None:
        """The notification of a message of a group chat for one of its members: the name of the chat as the title,
        and the name of the writer before the text. Nothing when the member read the chat up to the message, left the
        chat, or the message is gone."""
        if not share.startswith(PUSH_MARK):
            return super()._push_item(space, member, share, entry)
        group = self._group(space, share[len(PUSH_MARK):], member)
        found = self.team_store.room(space)
        rows = self._group_rows(space, group['id'], 'AND entry=?', (entry,)) if group else []
        if (not rows or found is None or found['state'] != ACTIVE
                or rows[0]['first'] <= self._group_read_position(space, group['id'], member)):
            return None
        view = self._group_message_views(space, group, member, rows)[0]
        return {'alert': {'title': notification_text(group['name'], limit=80, byte_limit=256),
                          'body': body_text(f'{view["writer_name"] or "A member"}: '
                                            f'{rows[0]["text"] if view["writer"] else agent_text(rows[0]["text"])}')},
                'thread': f'{space}:{group["id"]}', 'target': {'team': space, 'group': group['id']},
                'chat': chat_of(space, group['id']), 'badge': self._push_badge(found, member)}
