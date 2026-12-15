"""View as a member: each member of a space sees what another member of it sees, so that people who work together,
and a person who manages people, know what the other has on the screen (the owner, 2026-12-13: "anyone can see anyone
else's, managing up is more impt than managing down").

Who can. Each phone member of the space, of each other phone member of the same space. A phone of another space gets
403: the service decides this for each request, from the space of the phone.

What a member sees of another member, and what not:
- the layout of the member (its tabs or the one bar) and whether the member chose it, the text size and the pins;
- the pages of the space as the member has them, with the pins of the member first (each member of a space sees the
  same pages);
- the chats of the member as a list: a group chat that the viewer is in too has its name; each other chat of the
  member (a direct chat with an agent, a group chat without the viewer) is one row with `private` true: when it last
  changed and nothing else, so no title, no agent, no member and no word of a message.
INCLUDE_PRIVATE_CHATS is the one switch for that: true would add to each private row the name of its agent or of the
group chat and the first line of its last message. It is false and stays so (the owner's call, 2026-12-14). It is a
constant of this file: no settings file, no route, no command and no variable of the environment sets it, so turning
it on is a change of the code with its review. No route here gives the messages of a chat of another member, with
either value.

It is a view and nothing else: the routes below read. No route takes the member for a write, so nobody sends a
message, changes a layout or answers anything in the name of another member.

Each start is one line of `<data>/spaces/<space ID>/view-as.log`: the time, the viewer (ID and name) and the member (ID
and name), apart by a tab. The operator reads it with `coconuts member views`, and a member reads who looked at the
own view. A view without a start in the last START_SECONDS answers 409, so each hour of looking has its line.

Routes of the phone of a member of the space:
- `POST /v1/team/rooms/<space>/view-as` with `{"member": "<member ID>"}`: starts a view and writes the line. Never of
  the viewer's own member (400).
- `GET /v1/team/rooms/<space>/view-as/<member ID>`: the view, `{"room", "member", "name", "layout", "text", "pins",
  "pages", "chats", "private_chats"}`. `layout` is `{"id", "name", "by", "oneBar", "tabs"}`.
- `GET /v1/team/rooms/<space>/view-as`: `{"room", "views"}`, the starts of views of the reader's own member, the newest
  first: `at`, `viewer`, `viewer_name`.

Route of a tool of this Mac:
- `GET /v1/team/rooms/<space>/view-as`: `{"room", "views"}`, each line of the log, the newest first, at most 200.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from .service_base import ServiceError, now
from .member_prefs import OTHER_SPACE
from .space_settings import NO_SPACE, SPACE_ID

LOG = 'view-as.log'
START_SECONDS = 3600
INCLUDE_PRIVATE_CHATS = False
NOT_STARTED = 'Start the view of this member first.'
NO_MEMBER = 'This company has no such phone member.'


class ViewAs:
    """The routes of a view as a member. Service mixes this class in before MemberPrefs."""

    _view_started: dict = {}

    def _view_log(self, space: str) -> Path:
        if not SPACE_ID.fullmatch(space):
            raise ServiceError(404, NO_SPACE)
        return Path(self.root) / 'spaces' / space / LOG

    def _view_lines(self, space: str) -> list[dict]:
        """The starts of the log, the oldest first. A line that does not read is not there."""
        path = self._view_log(space)
        try:
            if path.is_symlink() or path.parent.is_symlink():
                return []
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return []
        fields = ('at', 'viewer', 'viewer_name', 'member', 'member_name')
        return [dict(zip(fields, parts)) for line in text.splitlines() if len(parts := line.split('\t')) == len(fields)]

    def _view_start(self, space: str, viewer: str, member: str) -> dict:
        with self.lock:
            names = dict(self.db.execute('SELECT member, name FROM team_phones WHERE room=?', (space,)).fetchall())
        if not isinstance(member, str) or member not in names:
            raise ServiceError(404, NO_MEMBER)
        if member == viewer:
            raise ServiceError(400, 'This is your own member: the app shows what you see.')
        path = self._view_log(space)
        for folder in (path.parent.parent, path.parent):
            folder.mkdir(mode=0o700, exist_ok=True)
            if folder.is_symlink() or not folder.is_dir():
                raise ServiceError(409, 'The folder of the log is a symbolic link or no folder.')
        clean = lambda text: ' '.join(str(text).split())  # noqa: E731
        line = '\t'.join((now(), viewer, clean(names.get(viewer, '')), member, clean(names[member]))) + '\n'
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(handle, 'a', encoding='utf-8') as stream:
            stream.write(line)
        self._view_started = {**self._view_started, (space, viewer, member): time.monotonic()}
        return {'room': space, 'member': member, 'name': names[member], 'seconds': START_SECONDS}

    def _view(self, space: str, viewer: str, member: str) -> dict:
        started = self._view_started.get((space, viewer, member))
        if started is None or time.monotonic() - started > START_SECONDS:
            raise ServiceError(409, NOT_STARTED)
        with self.lock:
            row = self.team_store.room(space)
            name = self.db.execute('SELECT name FROM team_phones WHERE room=? AND member=?', (space, member)).fetchone()
            if row is None or name is None:
                raise ServiceError(404, NO_MEMBER)
            directs = self._phone_space(row, member).get('bot_directs', [])
            groups = self._group_views(space, member) if self.team_phones else []
            shared = {view['id'] for view in (self._group_views(space, viewer) if self.team_phones else [])}
        chats = []
        for chat in directs:
            last = chat['last_message']
            chats.append({'kind': 'direct', 'private': True, 'at': last['created_at'],
                          **({'name': chat['bot_name'], 'line': last['text']} if INCLUDE_PRIVATE_CHATS else {})})
        for group in groups:
            last = group['last_message']
            at = (last or group)['created_at']
            if group['id'] in shared:
                chats.append({'kind': 'group', 'private': False, 'at': at, 'id': group['id'], 'name': group['name']})
            else:
                chats.append({'kind': 'group', 'private': True, 'at': at,
                              **({'name': group['name'], 'line': last['text'] if last else ''}
                                 if INCLUDE_PRIVATE_CHATS else {})})
        chats.sort(key=lambda chat: chat['at'], reverse=True)
        prefs = self.member_prefs(space, member)
        # The layouts can change between the two reads: then the first layout stands in, and the next read is right.
        layouts = self.space_layouts(space)['layouts']
        layout = next((item for item in layouts if item['id'] == prefs['layout']['id']), layouts[0])
        pages = [{key: page.get(key) for key in ('id', 'key', 'title', 'pinned', 'updated_at')}
                 for page in self._phone_library(space, member)['documents']]
        return {'room': space, 'member': member, 'name': name[0],
                'layout': dict(prefs['layout'], oneBar=layout['oneBar'], tabs=layout['tabs']),
                'text': prefs['text'], 'pins': [page['key'] for page in pages if page['pinned']],
                'pages': pages, 'chats': chats, 'private_chats': INCLUDE_PRIVATE_CHATS}

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        parts = path.strip('/').split('/')[2:]
        if len(parts) != 3 or parts[0] != 'rooms' or parts[2] != 'view-as' or method != 'GET':
            return super()._team_route(method, path, data)
        with self.lock:
            if self.team_store.room(parts[1]) is None:
                raise ServiceError(404, NO_SPACE)
        return {'room': parts[1], 'views': self._view_lines(parts[1])[::-1][:200]}

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        parts = path.strip('/').split('/')
        space, member = place[0], place[1]
        if len(parts) < 5 or parts[:3] != ['v1', 'team', 'rooms'] or parts[4] != 'view-as':
            return super().phone_request(method, path, data, place, repeat)
        # The space of the phone decides: a member views only the members of the own space. Each route below reads,
        # and no method writes anything of another member.
        if parts[3] != space:
            raise ServiceError(403, OTHER_SPACE)
        if parts[4:] == ['view-as'] and method == 'GET':
            mine = [view for view in self._view_lines(space) if view['member'] == member]
            return {'room': space, 'views': [{key: view[key] for key in ('at', 'viewer', 'viewer_name')}
                                             for view in mine[::-1][:50]]}
        if parts[4:] == ['view-as'] and method == 'POST':
            return self._view_start(space, member, data.get('member') if isinstance(data, dict) else None)
        if len(parts) == 6 and parts[4] == 'view-as' and method == 'GET':
            return self._view(space, member, parts[5])
        raise ServiceError(405, 'A view of a member only reads.')
