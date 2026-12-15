"""Photos and files in the chat of a phone member of a Mac with no person (docs/team-log.md,
"Phones of a Mac with no person").

A phone member is not in the log, so a file of its chat never goes to the relay. The file is a copy on this Mac only:
the bytes in `<data>/members/<member>/files/<file ID><suffix>` (folders 0700, file 0600), the folder of the member that
team_turns.member_rules names, and one row in `team_phone_files`. The limits are those of the team chats (team_files.py):
4 MB a file, 4 files a message, 320 MiB of one member in 90 days, and a draft goes after 24 hours.

- `POST /v1/team/rooms/<room>/files` with `{name, content, type?, width?, height?}`: a draft of the member.
- `POST .../directs/<agent>/messages` with `files`: the draft IDs of the member. TeamPhones._phone_send binds them to
  the message (_phone_files_bind). With files, the text can be empty.
- `GET .../directs/<agent>/messages/<message>/files/<id>`: the bytes. Only a file of a message of the chat of the member
  of the device with that agent; each other value answers 404.
- The turn of the agent gets one line for each file, with the path of the copy, so the agent on this Mac opens it.
- The agent sends a file into the chat with `POST /v1/gateway/files` (_phone_gateway_file), as in a team chat.

The layout of the member (GET and PUT `/v1/arrangement`, arrangement.py) is `<data>/members/<member>/layout.json`, with
the same safe read and write (_phone_layout). The answer of a GET also has `space`: the layouts of the space and the
layout of the member (space_settings.py), from the space's file `layout.json` in the folder of the space (the folder
of the agent that only this space has, _space_layout_folder). `coconuts company settings` writes the layouts of that
file; an agent or a person can edit it too.

A direct chat of a member of the log takes no file, as before. The space of a phone has `direct_files: true`, so the app
offers files only here.
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path
from secrets import token_hex
import time

from .service_base import ServiceError, digest, uid
from .team_files import DRAFT_SECONDS, FILE_BUDGET, GONE_DRAFT, GONE_FILE, SPACE_FULL, SPACE_SECONDS, FileContent, \
    checked_file
from .team_phones import checked_key
from .team_store import ACTIVE, MAX_FILES, MAX_TEXT, entry_id, unicode_text
from .team_turns import reply_entry

SCHEMA = '''
CREATE TABLE IF NOT EXISTS team_phone_files (member TEXT NOT NULL, id TEXT NOT NULL, room TEXT NOT NULL,
    name TEXT NOT NULL, type TEXT, size INTEGER NOT NULL, hash TEXT NOT NULL, width INTEGER, height INTEGER,
    created REAL NOT NULL, entry TEXT, PRIMARY KEY (member, id));
CREATE INDEX IF NOT EXISTS team_phone_files_entry ON team_phone_files (member, entry);
'''
FIELDS = ('id', 'name', 'type', 'size', 'width', 'height')
NO_FILES = 'Coconuts sends files in the chats of a company only.'
REPEATED = 'This idempotency key belongs to a different request.'


class TeamPhoneFiles:
    """The files of the chats of phone members. Service mixes this class in before TeamPhones."""

    def _init_team_phones(self, phones: bool) -> None:
        super()._init_team_phones(phones)
        if phones:
            self.db.executescript(SCHEMA)

    def _phone_file_path(self, member: str, file: str, name: str) -> Path:
        suffix = Path(name).suffix
        return self.root / 'members' / member / 'files' / (file + (suffix if re.fullmatch(r'\.\w{1,10}', suffix,
                                                                                        re.ASCII) else ''))

    def _phone_file_keep(self, space: str, member: str, item: dict, content: bytes, entry: str | None = None) -> dict:
        """Keep the bytes and the row of a checked upload (team_files.checked_file). A file ID that the member has
        already is a repeat: the same file answers its draft, and another one 409. The caller holds the transaction."""
        found = self.db.execute('SELECT name, type, size, hash, width, height FROM team_phone_files WHERE member=? '
                                'AND id=?', (member, item['id'])).fetchone()
        if found is not None:
            if tuple(found) != tuple(item[name] for name in ('name', 'type', 'size', 'hash', 'width', 'height')):
                raise ServiceError(409, REPEATED)
            return {name: item[name] for name in FIELDS}
        file = item['id']
        cutoff = time.time() - DRAFT_SECONDS
        for old, name, owner in self.db.execute('SELECT id, name, member FROM team_phone_files WHERE entry IS NULL '
                                                'AND created<?', (cutoff,)).fetchall():
            self._phone_file_path(owner, old, name).unlink(missing_ok=True)
        self.db.execute('DELETE FROM team_phone_files WHERE entry IS NULL AND created<?', (cutoff,))
        used = self.db.execute('SELECT COALESCE(SUM(size), 0) FROM team_phone_files WHERE member=? AND created>?',
                               (member, time.time() - SPACE_SECONDS)).fetchone()[0]
        if used + item['size'] > FILE_BUDGET:
            raise ServiceError(413, SPACE_FULL)
        self._phone_member_write(self._phone_file_path(member, file, item['name']), content)
        self.db.execute('''INSERT OR REPLACE INTO team_phone_files (member, id, room, name, type, size, hash, width,
            height, created, entry) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        (member, file, space, *(item[name] for name in ('name', 'type', 'size', 'hash', 'width',
                                                                         'height')), time.time(), entry))
        return {name: item[name] for name in FIELDS}

    def _phone_member_folders(self, path: Path) -> list[Path]:
        """The folders from `<data>/members` down to the folder of `path`, a path in the folder of a member."""
        top = self.root / 'members'
        return [top, *(folder for folder in reversed(path.parents) if folder.is_relative_to(top) and folder != top)]

    def _phone_member_write(self, path: Path, content: bytes) -> None:
        """Write a file of the folder of a member whole (0600), with its folders (0700). The agent can write in the
        folder of a member: a link there could send the bytes elsewhere, so a link in the chain answers 409."""
        for folder in self._phone_member_folders(path):
            try:
                folder.mkdir(mode=0o700)
            except FileExistsError:
                pass
            if folder.is_symlink() or not folder.is_dir():
                raise ServiceError(409, 'A folder of this member is a symbolic link or no folder. Coconuts keeps no '
                                        'file there.')
        # A new name that no link can hold: the open refuses an existing path and a link. The writes use paths, not
        # directory descriptors, by decision: the agent runs as this account with no sandbox and can write anywhere.
        part = path.with_name(f'.{token_hex(16)}.part')
        handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(handle, 'wb') as stream:
                stream.write(content)
            os.replace(part, path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    def _space_layout_folder(self, room: str, space: dict) -> tuple[str, Path] | None:
        """The agent whose folder holds the layout of the space, and that folder: the starter agent of the space, or an
        agent that only this space has. A shared agent cannot supply another space's layout. The caller holds the
        lock."""
        agents = {agent['id']: agent for agent in self._all('bots')}
        for bot in sorted(self.team_store.shares(room), key=lambda bot: bot != space['layout_agent']):
            folder = agents.get(bot, {}).get('folder') or agents.get(bot, {}).get('home')
            if (folder and not self.team_store.layout_owned_elsewhere(room, bot)
                    and (bot == space['layout_agent'] or self.team_store.rooms_of(bot) == [room])):
                return bot, Path(folder)
        return None

    def _phone_space_layout(self, room: str) -> dict | None:
        """Send only the tab settings from the space's own folder: `tabs`, each with its `kind` when the file says one
        (space_settings.py, which makes the layouts of the space from them)."""
        from .arrangement import NAME, STARTER_LAYOUT, read
        with self.lock:
            space = self.team_store.room(room)
            if space is None:
                return None
            tabs = None
            found = self._space_layout_folder(room, space)
            if found:
                bot, folder = found
                layout = read(folder / NAME)['arrangement']
                tabs = layout.get('tabs') if layout else None
                if tabs is None and bot == space['layout_agent']:
                    # An existing file can hold unrelated settings. Inherit the tabs without changing that file.
                    available, missing = self._starter_tabs(bot)
                    tabs = [tab for tab in available if tab not in missing]
            if tabs is None:
                # Only legacy spaces inherit the old bar without a dedicated agent.
                if space['layout_agent'] is not None:
                    return {'tabs': []}
                # The bar of before: not the tabs of a new company, which also has pages that such a space lacks.
                tabs = read(STARTER_LAYOUT)['arrangement']['legacyTabs']
            if not isinstance(tabs, list):
                return None
            fields = ('kind', 'name', 'symbol', 'key')
            return {'tabs': [{k: tab[k] for k in fields if isinstance(tab.get(k), str)}
                             for tab in tabs if isinstance(tab, dict)]}

    def _phone_layout(self, member: str, method: str, data: dict, repeat: str, room: str | None = None) -> dict:
        """GET and PUT /v1/arrangement of a phone member: `<data>/members/<member>/layout.json`, with the checks of
        arrangement.py. A link in the folder chain reads as a file that is no JSON object. A PUT with an
        Idempotency-Key runs once (TeamPhones._phone_replay)."""
        from .arrangement import NAME, checked, read
        path = self.root / 'members' / member / NAME
        if method == 'GET':
            # The space's file: `layout.json` in the folder of the member's space, with the same checks.
            # SpaceSettings._phone_layout makes the layouts of the space from it. A PUT never writes it.
            space = self._phone_space_layout(room) if room else None
            if any(folder.is_symlink() for folder in self._phone_member_folders(path)):
                return {'arrangement': None, 'error': f'{NAME} is not a JSON object.', 'space': space}
            return dict(read(path), space=space)

        def write():
            value, text = checked(data)
            with self.lock:
                if 'previous' in data:
                    current = self._phone_layout(member, 'GET', {}, '')
                    if 'error' in current or current['arrangement'] != data['previous']:
                        raise ServiceError(409, 'The layout changed. Try again.')
                self._phone_member_write(path, text.encode())
            return {'arrangement': value}
        return self._phone_replay(member, repeat, method, '/v1/arrangement', data, write)

    def _phone_files_bind(self, space: str, member: str, entry: str | None, ids) -> None:
        """Bind the drafts of a send to its message, or answer 400. Without `entry`, only check that each draft can
        still be bound. The caller holds the transaction, or the lock for a check."""
        if ids is None:
            return
        if (not isinstance(ids, list) or not 0 < len(ids) <= MAX_FILES or not all(map(entry_id, ids))
                or len(set(ids)) != len(ids)):
            raise ServiceError(400, f'Add 1 to {MAX_FILES} files to a message.')
        for file in ids:
            where = 'member=? AND room=? AND id=? AND entry IS NULL AND created>?'
            values = (member, space, file, time.time() - DRAFT_SECONDS)
            if not (self.db.execute(f'SELECT 1 FROM team_phone_files WHERE {where}', values).fetchone()
                    if entry is None else
                    self.db.execute(f'UPDATE team_phone_files SET entry=? WHERE {where}', (entry, *values)).rowcount):
                raise ServiceError(400, GONE_DRAFT)

    def _phone_files_same(self, member: str, entry: str, ids) -> bool:
        """True when a repeated send names the files of its first write. The caller holds the transaction."""
        bound = sorted(row[0] for row in self.db.execute('SELECT id FROM team_phone_files WHERE member=? AND entry=?',
                                                         (member, entry)))
        return bound == sorted(map(str, ids if isinstance(ids, list) else []))

    def _phone_file_bytes(self, path: Path, size: int, hash_: str) -> bytes | None:
        """The bytes of a stored file while they are still the bytes that were sent: no symbolic link, the same size
        and the same hash. The agent can write in the folder of the member, so a changed file is gone."""
        try:
            handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(handle, 'rb') as stream:
                content = stream.read(size + 1)
        except OSError:
            return None
        return content if len(content) == size and hashlib.sha256(content).hexdigest() == hash_ else None

    def _phone_files_of(self, member: str, entries: list[str]) -> dict[str, list[dict]]:
        """The files of the messages of a member, by entry, in the order of their upload. The caller holds the lock."""
        found: dict[str, list[dict]] = {}
        for row in self.db.execute(f'''SELECT entry, {", ".join(FIELDS)} FROM team_phone_files WHERE member=? AND
            entry IN ({", ".join("?" * len(entries))}) ORDER BY rowid''', (member, *entries)):
            found.setdefault(row[0], []).append(dict(zip(FIELDS, row[1:]), complete=True))
        return found

    # The hooks of TeamPhones and TeamTurns

    def phone_request(self, method, path, data, place, repeat=''):
        space, member = place
        parts = path.strip('/').split('/')
        if method in ('GET', 'PUT') and path == '/v1/arrangement':
            return self._phone_layout(member, method, data, repeat, space)
        if method == 'POST' and parts[:3] == ['v1', 'team', 'rooms'] and parts[4:] == ['files']:
            if parts[3] != space:
                raise ServiceError(404, 'This phone is not in this company.')
            checked_key(repeat)
            item, content = checked_file(data, digest(f'{space}:phone-file:{member}:{repeat}')[:32] if repeat
                                         else token_hex(16))
            with self.transaction():
                row = self.team_store.room(space)
                if row is None or row['state'] != ACTIVE or not self.db.execute(
                        'SELECT 1 FROM team_phones WHERE room=? AND member=?', (space, member)).fetchone():
                    raise ServiceError(409, 'This company is not active on this Mac now.')
                return {'room': space, 'file': self._phone_file_keep(space, member, item, content)}
        if (method == 'GET' and len(parts) == 10 and parts[:3] == ['v1', 'team', 'rooms'] and parts[4] == 'directs'
                and parts[6] == 'messages' and parts[8] == 'files'):
            if parts[3] != space:
                raise ServiceError(404, 'This phone is not in this company.')
            share = self._phone_share(space, parts[5])
            with self.lock:
                row = self.db.execute('''SELECT f.name, f.type, f.size, f.hash FROM team_phone_files f JOIN team_directs d
                    ON d.room=f.room AND d.entry=f.entry AND d.member=f.member WHERE f.member=? AND f.room=? AND f.entry=?
                    AND f.id=? AND d.bot=?''', (member, space, parts[7], parts[9], share)).fetchone()
            content = row and self._phone_file_bytes(self._phone_file_path(member, parts[9], row[0]), row[2], row[3])
            if content is None:
                raise ServiceError(404, GONE_FILE)
            return FileContent(content, row[0], row[1] or 'application/octet-stream')
        return super().phone_request(method, path, data, place, repeat)

    def _team_forget(self, room_id: str) -> None:
        """The rows and the bytes of the files of a space that this Mac forgets, also while the setting is off. The rows
        of a space that an earlier forget left go too."""
        super()._team_forget(room_id)
        with self.transaction():
            if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_phone_files'"
                                   ).fetchone():
                return
            gone = self.db.execute('SELECT member, id, name FROM team_phone_files WHERE room NOT IN '
                                   '(SELECT room FROM team_rooms)').fetchall()
            self.db.execute('DELETE FROM team_phone_files WHERE room NOT IN (SELECT room FROM team_rooms)')
        for member, file, name in gone:
            self._phone_file_path(member, file, name).unlink(missing_ok=True)

    def _phone_space(self, space: dict, member: str) -> dict:
        return dict(super()._phone_space(space, member), direct_files=True)

    def _phone_view(self, space, member, share, rows, threads=False):
        """Each message with its `files`. A quote (`reply`) has the files of its message too, so the app shows what a
        reply to a photo or a file is about."""
        views = super()._phone_view(space, member, share, rows, threads)
        quoted = [view['reply']['id'] for view in views if view['reply']]
        files = self._phone_files_of(member, [view['id'] for view in views] + quoted) if views else {}
        for view in views:
            view['files'] = files.get(view['id'], [])
            if view['reply']:
                view['reply']['files'] = files.get(view['reply']['id'], [])
        return views

    def _team_take(self, space: str, agent: str, chat: str):
        """The turn of a message of a phone member names each of its files with the path of its copy."""
        turn = super()._team_take(space, agent, chat)
        if isinstance(turn, dict) and not turn.get('late') and turn.get('direct') and self.team_phones:
            with self.lock:
                files = self._phone_files_of(turn['direct'], [turn['entry']]).get(turn['entry'], [])
            lines = [f'[File: {item["name"]}, {item["type"] or "no type"}, {item["size"]:,} bytes, '
                     f'{self._phone_file_path(turn["direct"], item["id"], item["name"])}]' for item in files]
            turn['text'] = '\n'.join(([turn['text']] if turn['text'] else []) + lines)
        return turn

    def _phone_gateway_file(self, data: dict, target: str, chat: tuple, agent: dict) -> dict:
        """POST /v1/gateway/files into the chat of a phone member: the file goes into `team_directs` of this Mac with
        a copy in the folder of the member, never into the log. Another direct chat takes no file."""
        space, bot_id, _, direct, thread = chat
        with self.lock:
            if self._phone_space_of(direct) != space:
                raise ServiceError(409, NO_FILES)
        turn_id, request, turn = data.get('turn_id'), None, None
        if turn_id is not None:
            with self.gateway_bridge.lock:
                turn = self.gateway_bridge.turns.get(turn_id) if isinstance(turn_id, str) else None
                if (turn is None or turn.state != 'active'
                        or (turn.home, turn.chat_id, turn.task_id) != (agent['home'], target, f'team:{space}:{bot_id}')):
                    raise ServiceError(409, 'This file no longer belongs to an active turn of this chat.')
                current = self._turns_replies.get(turn_id)
            if current is None or current.turn['direct'] != direct:
                raise ServiceError(409, 'This file has no active request in this chat.')
            request = current.turn['entry']
        name, caption = data.get('filename'), data.get('caption')
        text = caption if isinstance(caption, str) and caption != name else ''
        if len(text) > MAX_TEXT or not unicode_text(text or ' '):
            raise ServiceError(400, f'Use valid text of at most {MAX_TEXT:,} characters for a file caption.')
        trigger = data.get('message_id') if isinstance(data.get('message_id'), str) and data['message_id'] \
            else 'file:' + uid()
        import mimetypes
        upload = {'name': name, 'content': data.get('content_base64'),
                  'type': mimetypes.guess_type(name)[0] if isinstance(name, str) else None}
        file, entry = reply_entry(space, trigger, bot_id, 'file'), reply_entry(space, trigger, bot_id, 0)
        item, content = checked_file(upload, file)
        with self.transaction():
            first = self.db.execute("SELECT member, text, COALESCE(thread, '') FROM team_directs WHERE room=? AND "
                                    'entry=?', (space, entry)).fetchone()
            if first is not None:
                # A repeat of the same delivery: the same person, caption, conversation and file.
                bound = self.db.execute('SELECT id, name, hash FROM team_phone_files WHERE member=? AND entry=?',
                                        (direct, entry)).fetchall()
                if tuple(first) != (direct, text, thread or '') or [tuple(row) for row in bound] != [
                        (file, item['name'], item['hash'])]:
                    raise ServiceError(409, 'This delivery ID already belongs to another message.')
            else:
                if turn is not None:
                    # The turn can stop between its check above and this write.
                    with self.gateway_bridge.lock:
                        active = turn.state == 'active' and self.gateway_bridge.turns.get(turn_id) is turn
                    if not active or self._turns_replies.get(turn_id) is not current:
                        raise ServiceError(409, 'The request for this file has stopped.')
                share = self._team_share(space, bot_id, request, direct)
                if share is None:
                    raise ServiceError(409, 'Coconuts could not send the file to this chat.')
                self._phone_file_keep(space, direct, item, content, entry)
                # The file goes into the conversation of the chat ID (team_turns.chat_id).
                self._phone_write(space, entry, self.team_store.room(space)['member'], direct, share, text, thread=thread)
        if turn is not None:
            with self.gateway_bridge.lock:
                turn.file_sent = True
        return {'id': file, 'message_id': entry}
