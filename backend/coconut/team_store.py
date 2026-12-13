"""The copy of the team log on this Mac: spaces, members and entries in coconut.sqlite3 (docs/team-log.md).

Each table has the space ID in its key, because a Mac can be in more than one space.

- `team_rooms`: one row for each space of this Mac: its relay, its name, this Mac's member ID, the admin, and how far
  the sync read (`seq`). `profile` is what this Mac writes about itself in its `member` entry. `notifications` is the
  choice of the person of this Mac: a new message of the space notifies the phone. It never goes into the log.
- `team_entries`: the newest accepted write of each entry ID, with the payload as its member wrote it and the epoch of
  its body.
- `team_members`: the members that the app shows. It is a view of `team_entries`: the newest valid `member` entry
  of each member.
- `team_pending`: bodies that this Mac cannot open yet. It keeps the bytes and tries again later.
- `team_shares`: the agents of this Mac that author a page in the space, each with the entry ID of its `bot` entry. A
  tool adds and removes the row (TeamPages.team_share).
- `team_page_shares`: the pages that the person of an older full install shared with the space. This Mac writes no
  row here, and nothing reads the table: the audience of a page names the space.
- `team_page_entries`: the entry ID of each page of this Mac that the space has or had as a `page` entry.
- `team_bots` and `team_pages`: views of `team_entries` for the Library: the valid `bot` entries and the `page`
  entries of the other members. The Library list reads them and parses no payload. A page row also keeps the pin of
  this Mac and the time of the first write that this Mac saw.
- `team_names`: the last name that the store showed for each member and each agent. It stays after a `delete` entry,
  so a message of a member that left keeps a name, and a message of an agent can still name a valid `bot` entry.
- `team_reads`: the `first` of the own `member` entry of this Mac in each space. A notice notifies only after it
  (_note_notice_fresh), so the board that a Mac reads after a join notifies nothing.
- `team_direct_pins`: the direct chats that the person of an older full install pinned. This Mac writes no row here,
  and nothing reads the table.
- `team_triggers`: the direct messages that start a turn of an agent of this Mac, in the order in which this Mac accepted them (team_turns.py). `started` marks a trigger whose turn began, and `runs` counts its runs that began.
- `team_directs`: the direct messages that this Mac shows: one row for each `direct` entry whose box opens for this
  Mac, with `member`, the other member of the chat. `bot` is the `bot` entry of a chat with an agent, or null for a
  chat of two people, `page` the page that a message is about, and `preview` the link preview of the message as JSON,
  or null. Each row is a message of a chat of a person with an agent of this Mac: `member` is the person.
- `team_direct_threads`: the conversations of a direct chat with an agent (docs/team-log.md, "Conversations with an
  agent"): one row for each conversation that the person started (`thread`, the entry ID of its first message), made
  when that message first shows, and the read position (`read`) and the archive mark (`archived`, the `first` of the
  newest message at the archive) that the person set. `thread` is empty for the original conversation.
- `team_direct_reads`: the read position of this Mac in each direct chat of two people: one row for each space and
  other member.
- `team_bot_direct_reads`: the read position of this Mac in each direct chat with an agent: one row for each space and
  `bot` entry.
- `team_marks`: the lasting marks of this Mac. The mark `direct` of an older person's Mac stays, and nothing reads it.
  `corrected:<room>` means that the open of the store corrected a row of the space, and its event did not go out yet.
  `seat:<room>:<entry>` means that the Coconut agent of the writer's Mac wrote that direct message (`by` of its box),
  while its trigger waits or runs.
- `team_direct_waits`: the `direct` entries that the sync could not try with the key that they need yet, because the
  `member` entry of that key came later in the read. The end of the read tries each one again, then removes it.
- `team_removed`: the members that a `remove` entry of the admin took out of the space, each with the entry ID of that
  entry. A member here shows in no list, also when the store still has its `member` entry.
- `team_invites`: the invites that this Mac made: the hash of the ticket and its end. A removal by the admin removes
  the open ones on the relay first. The relay deletes the tickets of the other members at the removal.
- `team_reactions`: the reactions on the direct messages: one row for each `direct` entry whose box is a reaction,
  from its newest write. An empty emoji (taken back) keeps its row. `peer` and `bot` name the direct chat of the box,
  as `member` and `bot` of `team_directs` do. A view takes the row with the highest `seq` for each message, member and
  chat. The rows of `reaction` entries of the Team chat stay, and nothing reads them. A reaction of
  a phone member is a row with no entry of the log behind it (TeamPhones._phone_react): an ID that starts with
  `phone-`, `seq` 0, and `peer` and `member` the phone member.
- `team_message_files`: the files that the messages of the Team chat named, until 2026-12-04. Nothing reads it.

A space has no Team chat and no named chats since 2026-12-04. These tables stay in the database, and no code reads or
writes them: `team_messages`, `team_chats`, `team_chat_reads`, `team_thread_reads`, `team_chat_pins`,
`team_chat_mutes`, `team_erased`, `team_agent_mail`, `team_file_pieces` and `team_file_drafts`.

This Mac reads no typing sign of an agent and no reaction in the box of a `direct` entry (TeamSync._team_open_boxes).

`TeamStore.accept` holds the "Rules for a Mac that reads an entry" of the contract. The secrets of a space are not
here: team_keys.py keeps them in a private file. The caller holds the transaction of each write.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import logging
import re
import time
import unicodedata

from .team_asks import ask_fields
from .team_relay import HEX32, HEX64, number

log = logging.getLogger(__name__)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS team_rooms (room TEXT PRIMARY KEY, relay TEXT NOT NULL, name TEXT NOT NULL,
    member TEXT NOT NULL, admin TEXT NOT NULL, state TEXT NOT NULL, epoch INTEGER NOT NULL,
    seq INTEGER NOT NULL DEFAULT 0, profile TEXT NOT NULL, created_at TEXT NOT NULL,
    notifications INTEGER NOT NULL DEFAULT 1, layout_agent TEXT);
CREATE TABLE IF NOT EXISTS team_entries (room TEXT NOT NULL, id TEXT NOT NULL, seq INTEGER NOT NULL,
    first INTEGER NOT NULL, member TEXT NOT NULL, kind TEXT NOT NULL, rev INTEGER NOT NULL, at INTEGER NOT NULL,
    kept INTEGER NOT NULL, payload TEXT NOT NULL, epoch INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, id));
CREATE TABLE IF NOT EXISTS team_members (room TEXT NOT NULL, member TEXT NOT NULL, name TEXT NOT NULL,
    avatar TEXT NOT NULL, color TEXT NOT NULL, agreement TEXT NOT NULL, entry TEXT NOT NULL,
    bot_only INTEGER NOT NULL DEFAULT 0, direct INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, member));
CREATE TABLE IF NOT EXISTS team_pending (room TEXT NOT NULL, id TEXT NOT NULL, seq INTEGER NOT NULL,
    first INTEGER NOT NULL, member TEXT NOT NULL, at INTEGER NOT NULL, kept INTEGER NOT NULL, body BLOB NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY (room, id));
CREATE TABLE IF NOT EXISTS team_shares (room TEXT NOT NULL, bot TEXT NOT NULL, entry TEXT NOT NULL,
    PRIMARY KEY (room, bot));
CREATE TABLE IF NOT EXISTS team_page_shares (room TEXT NOT NULL, document TEXT NOT NULL,
    PRIMARY KEY (room, document));
CREATE INDEX IF NOT EXISTS team_page_shares_document ON team_page_shares (document);
CREATE TABLE IF NOT EXISTS team_page_entries (room TEXT NOT NULL, document TEXT NOT NULL, entry TEXT NOT NULL,
    PRIMARY KEY (room, document));
CREATE TABLE IF NOT EXISTS team_bots (room TEXT NOT NULL, entry TEXT NOT NULL, member TEXT NOT NULL,
    name TEXT NOT NULL, avatar TEXT NOT NULL, color TEXT NOT NULL, open INTEGER NOT NULL DEFAULT 0,
    direct INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_pages (room TEXT NOT NULL, entry TEXT NOT NULL, member TEXT NOT NULL,
    valid INTEGER NOT NULL, bot TEXT, version INTEGER, key TEXT, title TEXT, format TEXT, summary TEXT, size INTEGER, rev INTEGER,
    expires_at TEXT, created_at TEXT, updated_at TEXT, pinned INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_messages (room TEXT NOT NULL, entry TEXT NOT NULL, first INTEGER NOT NULL,
    member TEXT NOT NULL, bot TEXT, text TEXT NOT NULL, reply_to TEXT, mentions TEXT NOT NULL, created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL, edited INTEGER NOT NULL, chat TEXT, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_names (room TEXT NOT NULL, entry TEXT NOT NULL, member TEXT NOT NULL,
    kind TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY (room, entry));
CREATE INDEX IF NOT EXISTS team_names_member ON team_names (room, member, kind);
CREATE TABLE IF NOT EXISTS team_reads (room TEXT PRIMARY KEY, first INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS team_triggers (number INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL,
    bot TEXT NOT NULL, entry TEXT NOT NULL, started INTEGER NOT NULL DEFAULT 0, UNIQUE (room, bot, entry));
CREATE TABLE IF NOT EXISTS team_agent_mail (number INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL,
    bot TEXT NOT NULL, entry TEXT NOT NULL, UNIQUE (room, bot, entry));
CREATE TABLE IF NOT EXISTS team_directs (room TEXT NOT NULL, entry TEXT NOT NULL, first INTEGER NOT NULL,
    writer TEXT NOT NULL, member TEXT NOT NULL, text TEXT NOT NULL, reply_to TEXT, created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL, edited INTEGER NOT NULL, bot TEXT, page TEXT, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_direct_threads (room TEXT NOT NULL, member TEXT NOT NULL, bot TEXT NOT NULL,
    thread TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0, archived INTEGER, PRIMARY KEY (room, member, bot, thread));
CREATE TABLE IF NOT EXISTS team_direct_reads (room TEXT NOT NULL, member TEXT NOT NULL, first INTEGER NOT NULL,
    PRIMARY KEY (room, member));
CREATE TABLE IF NOT EXISTS team_bot_direct_reads (room TEXT NOT NULL, bot TEXT NOT NULL, first INTEGER NOT NULL,
    PRIMARY KEY (room, bot));
CREATE TABLE IF NOT EXISTS team_marks (mark TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS team_direct_waits (room TEXT NOT NULL, entry TEXT NOT NULL, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_removed (room TEXT NOT NULL, member TEXT NOT NULL, entry TEXT NOT NULL,
    PRIMARY KEY (room, member));
CREATE TABLE IF NOT EXISTS team_invites (room TEXT NOT NULL, hash TEXT NOT NULL, expires INTEGER NOT NULL,
    PRIMARY KEY (room, hash));
CREATE TABLE IF NOT EXISTS team_erased (room TEXT NOT NULL, entry TEXT NOT NULL, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_chats (room TEXT NOT NULL, entry TEXT NOT NULL, first INTEGER NOT NULL,
    name TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (room, entry));
CREATE TABLE IF NOT EXISTS team_chat_reads (room TEXT NOT NULL, chat TEXT NOT NULL, first INTEGER NOT NULL,
    PRIMARY KEY (room, chat));
CREATE TABLE IF NOT EXISTS team_thread_reads (room TEXT NOT NULL, chat TEXT NOT NULL, thread TEXT NOT NULL,
    first INTEGER NOT NULL, PRIMARY KEY (room, chat, thread));
CREATE TABLE IF NOT EXISTS team_chat_mutes (room TEXT NOT NULL, chat TEXT NOT NULL, PRIMARY KEY (room, chat));
CREATE TABLE IF NOT EXISTS team_chat_pins (room TEXT NOT NULL, chat TEXT NOT NULL, PRIMARY KEY (room, chat));
CREATE TABLE IF NOT EXISTS team_direct_pins (room TEXT NOT NULL, chat TEXT NOT NULL, PRIMARY KEY (room, chat));
CREATE TABLE IF NOT EXISTS team_file_pieces (room TEXT NOT NULL, entry TEXT NOT NULL, member TEXT NOT NULL,
    file TEXT NOT NULL, piece INTEGER NOT NULL, size INTEGER NOT NULL, received REAL NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (room, entry));
CREATE INDEX IF NOT EXISTS team_file_pieces_file ON team_file_pieces (room, member, file, piece);
CREATE INDEX IF NOT EXISTS team_file_pieces_received ON team_file_pieces (received);
-- The entries of one kind and one member of a room in the order of `at`.
CREATE INDEX IF NOT EXISTS team_entries_kind ON team_entries (room, kind, member, at);
CREATE TABLE IF NOT EXISTS team_message_files (room TEXT NOT NULL, message TEXT NOT NULL, member TEXT NOT NULL,
    file TEXT NOT NULL, size INTEGER NOT NULL, hash TEXT NOT NULL, checked TEXT, PRIMARY KEY (room, message, file));
CREATE INDEX IF NOT EXISTS team_message_files_file ON team_message_files (room, member, file);
CREATE TABLE IF NOT EXISTS team_file_drafts (room TEXT NOT NULL, id TEXT NOT NULL, name TEXT NOT NULL, type TEXT,
    size INTEGER NOT NULL, hash TEXT NOT NULL, width INTEGER, height INTEGER, created REAL NOT NULL,
    data BLOB NOT NULL, PRIMARY KEY (room, id));
-- A store from before team_names gets the names that it shows now. A later accept keeps them current.
INSERT OR IGNORE INTO team_names (room, entry, member, kind, name)
    SELECT room, entry, member, 'member', name FROM team_members;
INSERT OR IGNORE INTO team_names (room, entry, member, kind, name)
    SELECT room, entry, member, 'bot', name FROM team_bots;
'''
TABLES = ('team_rooms', 'team_entries', 'team_members', 'team_pending', 'team_shares', 'team_page_shares',
          'team_page_entries', 'team_bots', 'team_pages', 'team_messages', 'team_names', 'team_reads', 'team_triggers',
          'team_directs', 'team_direct_threads', 'team_direct_reads', 'team_bot_direct_reads', 'team_direct_waits', 'team_removed',
          'team_invites', 'team_agent_mail',
          'team_erased', 'team_chats', 'team_chat_reads', 'team_thread_reads', 'team_chat_mutes', 'team_chat_pins',
          'team_direct_pins',
          'team_reactions', 'team_file_pieces', 'team_message_files',
          'team_file_drafts')
# The table of the reactions and its index for the views. The store makes both in `migrate`, so a store of an older
# version reads its stored `reaction` entries one time when it gets the table (_read_reactions_again). The state is a
# function of the newest write of each entry only, so each Mac shows the same reactions for the same log, in whatever
# order it applies the entries.
REACTIONS_TABLE = '''CREATE TABLE team_reactions (room TEXT NOT NULL, entry TEXT NOT NULL, message TEXT NOT NULL,
    member TEXT NOT NULL, emoji TEXT NOT NULL, seq INTEGER NOT NULL, peer TEXT, bot TEXT, PRIMARY KEY (room, entry))'''
# The index of the views. It starts with the chat of a message (`room`, `message`, `peer`, `bot`), so a view reads only
# the rows of its own chat, and then has `member`, `seq` and `emoji`, so SHOWN_REACTIONS reads the rows of each member
# in one pass in the order of the index, from the index alone.
REACTIONS_INDEX = '''CREATE INDEX team_reactions_message ON team_reactions
    (room, message, peer, bot, member, seq, emoji)'''
# The reactions that show on the messages of one chat: for each message and member, the row with the highest `seq`
# in that chat (the same `peer` and `bot`), when its emoji is not empty. The values are the space, the entry IDs of
# the messages as a JSON list, `peer` and `bot`.
# The inner query has one MAX() and a bare column `emoji`. This is no fault: SQLite gives each bare column of such a
# query from the row that has the maximum (https://sqlite.org/lang_select.html, "Bare columns in an aggregate query").
# So `emoji` is the emoji of the newest row of each message and member. The query reads each row of the chat on these
# messages one time, and runs no subquery for each row.
# The reaction of one member on one message of one chat: its row with the highest `seq`. The index
# team_reactions_message has these columns in this order, so one search finds the row. The values are the space, the
# message, `peer`, `bot` and the member.
OWN_REACTION = '''SELECT emoji FROM team_reactions WHERE room=? AND message=? AND peer IS ? AND bot IS ? AND member=?
    ORDER BY seq DESC LIMIT 1'''
SHOWN_REACTIONS = '''SELECT message, emoji, member FROM (
    SELECT message, member, emoji, MAX(seq) AS seq FROM team_reactions
    WHERE room=? AND message IN (SELECT value FROM json_each(?)) AND peer IS ? AND bot IS ?
    GROUP BY message, member)
    WHERE emoji!='' ORDER BY seq'''
# The emoji of a reaction, in the order of the view of a message (docs/team-log.md, "Reactions"): thumbs up, red heart
# (with the variation selector 16), face with tears of joy, face with open mouth, crying face, folded hands.
REACTIONS = ('\U0001F44D', '\u2764\ufe0f', '\U0001F602', '\U0001F62E', '\U0001F622', '\U0001F64F')
ROOM_FIELDS = ('room', 'relay', 'name', 'member', 'admin', 'state', 'epoch', 'seq', 'profile', 'created_at',
               'notifications', 'layout_agent')
ENTRY_FIELDS = ('id', 'seq', 'first', 'member', 'kind', 'rev', 'at', 'kept', 'payload')
MEMBER_FIELDS = ('member', 'name', 'avatar', 'color', 'agreement', 'entry', 'bot_only', 'direct')
PENDING_FIELDS = ('id', 'seq', 'first', 'member', 'at', 'kept', 'body', 'reason')
PAGE_FIELDS = ('key', 'title', 'format', 'summary', 'size', 'rev', 'expires_at', 'created_at', 'updated_at', 'pinned')
# What the Library of the phone gets for a space page and a space agent. TeamStore.library reads these rows.
LIBRARY_PAGE = ('room', 'entry', 'bot', 'team', *PAGE_FIELDS)
# The key of a space page that the Library does not list starts with one of these: an agent's copy of a support
# conversation or of the customer satisfaction, and of the to-do lists. The screens of the app that read these pages
# went on 2026-12-04, and the Library still leaves the pages out.
APP_PAGES = ('support-', 'todos-')
LIBRARY_BOT = ('room', 'entry', 'name', 'avatar', 'color', 'team', 'member', 'member_name')
TEAM_BOT = ('entry', 'member', 'name', 'avatar', 'color', 'open', 'direct')
# What a direct chat of the phone gets for a message. TeamStore.directs reads these rows. `member` is the other
# member of the chat, and `writer` is the member that wrote the message. `bot` is the entry ID of the `bot` entry of a
# chat with an agent, or null for a chat of two people. `page` is the entry ID of the page that a message is about.
DIRECT_FIELDS = ('entry', 'first', 'writer', 'member', 'member_name', 'text', 'reply_to', 'created_at', 'updated_at',
                 'edited', 'bot', 'bot_name', 'page', 'preview', 'thread', 'ask', 'answer')
# The conversation of a direct message with an agent: its `thread` while a row of team_direct_threads says that the person
# of the chat started that conversation, else null (the original conversation). The check runs at read time, so the
# order in which the entries come does not count, and the removal of the first message keeps the conversation.
THREAD_OF = '''(SELECT t.thread FROM team_direct_threads t WHERE t.room=d.room AND t.member=d.member AND t.bot=d.bot
    AND t.thread=d.thread AND t.thread!='')'''
# The read position of the conversation of a message: 0 without a row.
THREAD_READ = f'''COALESCE((SELECT t.read FROM team_direct_threads t WHERE t.room=d.room AND t.member=d.member
    AND t.bot=d.bot AND t.thread=COALESCE({THREAD_OF}, '')), 0)'''
# A direct message with `bot` shows only while `bot` names a `bot` entry of the member of the chat that the store showed
# once (team_names). The `bot` entry can come after the message, so the check runs at read time.
SHOWN_DIRECT = '''(d.bot IS NULL OR EXISTS (SELECT 1 FROM team_names b WHERE b.room=d.room AND b.entry=d.bot
    AND b.kind='bot' AND b.member=d.member))'''
# A message of a direct chat with an agent of this Mac shows only while `bot` names a `bot`
# entry of this Mac that the store showed once (team_names).
OWN_BOT_DIRECT = '''EXISTS (SELECT 1 FROM team_names b JOIN team_rooms r ON r.room=b.room WHERE b.room=d.room
    AND b.entry=d.bot AND b.kind='bot' AND b.member=r.member)'''
# The event of each transaction that changes a direct chat of two people: `{"team": <room>, "member": <other member>}`.
# GET /v1/updates then has `team_directs_changed`.
DIRECTS_EVENT = 'team_directs.updated'
# The event of each transaction that changes a direct chat with an agent: `{"team": <room>, "bot": <team agent ID>}`.
# GET /v1/updates then has `team_bot_directs_changed`.
BOT_DIRECTS_EVENT = 'team_bot_directs.updated'
# A reader shows the typing sign of an agent for this many seconds after a sign with `on` true (team_typing.py).
TYPING_BOT_SECONDS = 30
# The prefix of a mark in `team_marks` for a space whose rows the open of the store corrected, until its event goes out.
CORRECTED_MARK = 'corrected:'
# The prefix of a mark in `team_marks` for a direct message that Coconut wrote in its person's seat, while its trigger
# waits or runs.
SEAT_MARK = 'seat:'
# The mark in `team_marks` of the first start of the version in which a reply in words leaves a question open, with its
# time. The card code of an older Mac of the space still reads it, so a new store writes it too; this version reads it
# nowhere.
WORDS_MARK = 'words-open:'
# The repair of the marks at a start (TeamStore._read_marks_again) reads a kept `member` or `bot` payload only up to this
# size. An honest one has at most some kilobytes: four short text fields of at most 80 code points and a key.
MAX_MARK_PAYLOAD = 1 << 20
# The longest wait of that repair, and of the event after it, for the write lock of another connection. A write of the
# service lasts some milliseconds, and the next start tries again, so a start never waits long for it.
MARK_WAIT_MS = 1000
# The limits of a `message` entry, in Unicode code points and in entry IDs.
MAX_TEXT = 16000
# The limits of the texts of a link preview, in Unicode code points (docs/team-log.md, "Link previews").
MAX_PREVIEW_URL = 2000
MAX_PREVIEW_TITLE = 200
MAX_PREVIEW_SITE = 100
PREVIEW_LIMITS = {'url': MAX_PREVIEW_URL, 'title': MAX_PREVIEW_TITLE, 'site': MAX_PREVIEW_SITE}
# The limits of the files of a message (docs/team-log.md, "Files"). A piece holds CHUNK bytes, so its body with the
# base64 text and the seal stays under the 1 MiB of the relay.
MAX_FILES = 4
MAX_FILE = 4 * 1024 * 1024
CHUNK = 720 * 1024
MAX_PIECES = -(-MAX_FILE // CHUNK)
MAX_FILE_NAME = 160
MAX_FILE_TYPE = 100
MAX_SIDE = 20000
# The longest base64 text of a piece. A longer `data` does not fit, so the decode never reads more.
MAX_PIECE_TEXT = 4 * -(-CHUNK // 3)
# A message queues a turn of an agent, or notifies the phone of a person, only while it is younger than this when this
# Mac accepts it. An older message is history, for example the log that a Mac reads after it joins. The turn can start
# later (team_turns.START_SECONDS).
TRIGGER_SECONDS = 3600
# At most this many triggers wait for one agent in one space. A member can mention the agent again later.
MAX_WAITING = 8
TRIGGER_FIELDS = ('number', 'room', 'bot', 'entry', 'started', 'runs')
# The chat of a trigger `t` in which its turns run one at a time (TeamTurns): each conversation of each direct chat
# (`direct:<member>:<thread>`, an empty thread for the original one). Other chats run at once. A trigger of a message of
# the Team chat, of a version before 2026-12-04, has `chats`: its turn finds no direct message and drops it.
TRIGGER_CHAT = f'''COALESCE((SELECT 'direct:' || d.member || ':' || COALESCE({THREAD_OF}, '') FROM team_directs d
    WHERE d.room=t.room AND d.entry=t.entry), 'chats')'''
# With the group chats of phone members (team_groups.py): a trigger of a message of a group chat has `group:<group>`.
GROUP_TRIGGER_CHAT = f'''COALESCE((SELECT 'group:' || g.grp FROM team_group_messages g WHERE g.room=t.room
    AND g.entry=t.entry), {TRIGGER_CHAT})'''
# The end date of a page as documents.end_time writes it.
PAGE_END = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ')

# The states of a space on this Mac.
JOINING = 'joining'  # The Mac has its keys, and the relay did not answer the join yet.
ACTIVE = 'active'    # The Mac is a member and copies the log.
REMOVED = 'removed'  # The relay no longer knows the token of this Mac. The copy of the log stays.
GONE = 'gone'        # The relay no longer has the space. The copy of the log stays.

# What `accept` did with an entry.
STORED = 'stored'    # The entry is in the store now.
PENDING = 'pending'  # The Mac keeps the bytes and tries again later.
SAME = 'same'        # The store already has this write.
SKIPPED = 'skipped'  # The entry is from before this Mac joined, and it cannot get the space key of that epoch.
DROPPED = 'dropped'  # The body does not open, or its payload is not the payload of an entry.
REFUSED = 'refused'  # The body opens, and a rule of the contract refuses the entry.

# The longest life of a ticket on the relay (docs/team-log.md, "Limits"). The Mac forgets the record of an invite only
# this long after its saved end, because the relay starts its own count later than this Mac, and its clock can differ.
MAX_TICKET_SECONDS = 7 * 86400

# Only the admin writes these kinds (rule 4).
ADMIN_KINDS = ('remove', 'key', 'erase', 'chat')
MAX_KIND = 64
# The fields of a `member` entry, with the most Unicode code points of each.
MEMBER_LIMITS = {'name': 80, 'avatar': 80, 'color': 20}
# A public agreement key: 32 bytes as unpadded base64url.
AGREEMENT = re.compile(r'[A-Za-z0-9_-]{43}')
# A `key` entry has a box for at most this many members: each member of a full space but the admin.
MAX_BOXES = 64
# The longest text of a box that a reader takes. A box of the contract has 80 characters.
MAX_BOX = 1024
# The epoch of a body is a 32-bit number.
MAX_EPOCH = 2 ** 32 - 1
# The kinds of the kept entries that a Mac writes again with the space key of a new epoch (TeamEpochs).
WRITTEN_AGAIN = ('member', 'bot', 'page', 'chat', 'member_chat', 'notice', 'seen', 'usage')
# Notices of a space (docs/team-log.md, "Notices"): the four kinds, the most code points of a text, the most active
# notices of a space, and the most notices that one `seen` entry names.
NOTICE_TYPES = ('announcement', 'status', 'rule', 'deadline')
MAX_NOTICE_TEXT = 500
MAX_SEEN = 200
# A time of a notice: UTC text such as 2026-11-20T17:00:00Z, at most this long.
MAX_NOTICE_TIME = 40
# The usage that a person's Mac shares for the leaderboard (docs/team-log.md, "Usage"): the most days of one entry, the
# whole numbers of a day, and the highest spend of a day that a reader takes.
MAX_USAGE_DAYS = 90
USAGE_COUNTS = ('turns', 'model_calls', 'tool_calls', 'working_seconds', 'input_tokens', 'output_tokens',
                'cache_read_tokens', 'cache_write_tokens', 'reasoning_tokens')
MAX_USAGE_COUNT = 2 ** 53 - 1
MAX_USAGE_COST = 1e9
USAGE_DAY = re.compile(r'\d{4}-\d\d-\d\d')


def unicode_text(value) -> bool:
    """True when a value is a str that UTF-8 can encode.

    JSON can carry a lone surrogate such as "\\ud800", and json.loads gives it. The binding of SQLite cannot store
    such a str, so a field with one does not fit.
    """
    if not isinstance(value, str):
        return False
    try:
        value.encode('utf-8')
    except UnicodeEncodeError:
        return False
    return True


def read_payload(data) -> tuple[str, dict] | None:
    """The text and the fields of a payload: one JSON object in UTF-8 with a `kind` and a `rev` from 1 to
    MAX_NUMBER. Else None."""
    try:
        text = bytes(data).decode('utf-8')
        fields = json.loads(text)
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(fields, dict):
        return None
    kind, rev = fields.get('kind'), fields.get('rev')
    if not unicode_text(kind) or not 0 < len(kind) <= MAX_KIND or not number(rev, 1):
        return None
    # The text is the bytes of the payload, which are valid UTF-8, so SQLite can store it.
    return text, fields


def profile_fields(fields: dict) -> dict | None:
    """The name, avatar and color of a `member` or a `bot` payload, or None when a field does not fit."""
    result = {}
    for name, limit in MEMBER_LIMITS.items():
        value = fields.get(name, '')
        if not unicode_text(value) or len(value) > limit:
            return None
        result[name] = value
    return result if result['name'] else None


def bot_fields(fields: dict) -> dict | None:
    """The profile of a `bot` payload and its marks `open` and `direct`, or None when a field of the profile does not
    fit.

    `open` is true only for the JSON value true: a team-only Mac writes it for an agent that answers each member of the
    space. A missing field and each other value are false, so a value that does not fit hides no agent. A reader trusts
    the mark only for the list of the agents that a member can name in the chat. The mark `direct` (the agent answers
    direct messages) follows the same rule.
    """
    result = profile_fields(fields)
    return dict(result, open=fields.get('open') is True, direct=fields.get('direct') is True) if result else None


def member_fields(fields: dict) -> dict | None:
    """The name, avatar, color and agreement key of a `member` payload, or None when a field does not fit. Also the
    mark `bot_only`: true only for the JSON value true, which a Mac without a person writes. A missing field and each
    other value are false, so a value that does not fit hides no member. The mark `direct` (this member reads direct
    messages) follows the same rule."""
    result = profile_fields(fields)
    agreement = fields.get('agreement')
    if not result or not agreement_key(agreement):
        return None
    return dict(result, agreement=agreement, bot_only=fields.get('bot_only') is True,
                direct=fields.get('direct') is True)


def page_fields(fields: dict) -> dict | None:
    """What the Library shows of a `page` payload, or None when the page breaks a rule of a local save.

    The writer checked the page too, but this Mac does not trust that check. The rules are the ones of
    documents.page_to_save, and the text must be valid Unicode text before a rule or SQLite reads it.
    """
    from .documents import page_to_save
    from .service_base import ServiceError
    agent, ends, summary = fields.get('bot'), fields.get('expires_at'), fields.get('summary')
    if not isinstance(agent, str) or not HEX32.fullmatch(agent):
        return None
    if ends is not None and not page_end(ends):
        return None
    if not all(unicode_text(fields.get(name)) for name in ('key', 'title', 'format', 'content')):
        return None
    if summary is not None and not unicode_text(summary):
        return None
    try:
        key, title, page_format, content, summary = page_to_save(fields)
    except ServiceError:
        return None
    return dict(bot=agent, key=key, title=title, format=page_format, summary=(summary or '').strip() or None,
                size=len(content.encode()), expires_at=ends)


def page_end(value) -> bool:
    """True when an end date of a page is a real UTC time as documents.end_time writes it. The pattern alone takes,
    for example, a 13th month, and strptime alone takes a month of one digit."""
    if not isinstance(value, str) or not PAGE_END.fullmatch(value):
        return False
    try:
        datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ')
    except ValueError:
        return False
    return True


def relay_time(at: int) -> str | None:
    """The `at` of the relay (milliseconds since 1970) as the UTC text of a local page, or None when the time
    is past the year 9999. The relay sends a whole number up to 2^53 - 1, and Python has no date that late."""
    try:
        moment = datetime.fromtimestamp(at / 1000, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None
    return moment.isoformat(timespec='microseconds').replace('+00:00', 'Z')


def entry_id(value) -> bool:
    """True when a value of JSON is an entry ID: 32 lowercase hex characters."""
    return isinstance(value, str) and HEX32.fullmatch(value) is not None


def preview_fields(value, text: str) -> dict | None:
    """The link preview of a message (docs/team-log.md, "Link previews"), or None when it is absent or does not fit.

    The preview is an object with exactly `url`, `title` and `site`. Each is a str of at most its limit in
    PREVIEW_LIMITS, as sent, and of valid Unicode text without a line break. `title` and `site` are not empty after a
    trim, and the result has them trimmed. `url` is not empty, starts with `http://` or `https://`, and `text` contains
    it exactly. A preview that does not fit never makes its message invalid: the message shows without it.

    Another member can write a preview of up to 1 MiB, so the cheap checks come first: the count of the keys, then the
    type and the length of each value. Each later step reads at most PREVIEW_LIMITS code points of a value. The search
    of `url` in `text` reads a url of at most MAX_PREVIEW_URL code points in a text that its reader limits to
    MAX_TEXT code points.
    """
    if not isinstance(value, dict) or len(value) != len(PREVIEW_LIMITS) or any(
            name not in value for name in PREVIEW_LIMITS):
        return None
    if not all(isinstance(value[name], str) and len(value[name]) <= limit for name, limit in PREVIEW_LIMITS.items()):
        return None
    if not all(unicode_text(value[name]) and value[name].splitlines() == [value[name]] for name in PREVIEW_LIMITS):
        return None
    url, title, site = value['url'], value['title'].strip(), value['site'].strip()
    if not (url and title and site) or not url.startswith(('http://', 'https://')) or url not in text:
        return None
    return dict(url=url, title=title, site=site)


def stored_preview(preview: dict | None) -> str | None:
    """The text of the column `preview` for a checked preview, or None."""
    return json.dumps(preview, ensure_ascii=False) if preview else None


def preview_view(stored: str | None) -> dict | None:
    """The `preview` of a message view: the object of the column `preview`, or None."""
    return json.loads(stored) if stored else None


def file_name(value) -> bool:
    """True when a value is the name of a file: 1 to MAX_FILE_NAME code points of valid Unicode text, with no `/`, no
    `\\`, no control character, and not `.` or `..`. So the name is never a path."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_FILE_NAME or not unicode_text(value):
        return False
    return value not in ('.', '..') and not any(
        character in '/\\' or unicodedata.category(character) == 'Cc' for character in value)


def media_type(value) -> bool:
    """True when a value is the media type of a file: 1 to MAX_FILE_TYPE printable ASCII characters."""
    return isinstance(value, str) and 0 < len(value) <= MAX_FILE_TYPE and all(' ' <= c <= '~' for c in value)


def whole_number(value, low: int, high: int) -> bool:
    """True when a value of JSON is a whole number from `low` to `high`. JSON true is no number here."""
    return type(value) is int and low <= value <= high


def piece_fields(fields: dict) -> dict | None:
    """What a `file` payload holds, or None when a field does not fit (docs/team-log.md, "Files"). `file` is a file ID,
    `index` is a whole number from 0 to MAX_PIECES - 1, and `data` is standard base64 of 1 to CHUNK bytes. The result
    has the bytes in `data`. The length of the text is checked before the decode, so a long `data` costs no work."""
    file, index, data = fields.get('file'), fields.get('index'), fields.get('data')
    if not entry_id(file) or not whole_number(index, 0, MAX_PIECES - 1):
        return None
    if not isinstance(data, str) or not 0 < len(data) <= MAX_PIECE_TEXT or not data.isascii():
        return None
    try:
        data = base64.b64decode(data, validate=True)
    except ValueError:
        return None
    return dict(file=file, index=index, data=data) if 0 < len(data) <= CHUNK else None


def shown_text(text: str, files: str | None) -> str:
    """The text that the chat list and a notification show for a message: its text, or for a message with an empty
    text "Photo" when its first file is an image, else the name of its first file. `files` is the column `files`."""
    if text or not files:
        return text
    first = json.loads(files)[0]
    return 'Photo' if (first['type'] or '').startswith('image/') else first['name']


def notice_time(value) -> str | None:
    """A time of a notice as UTC text, or None when it is absent or does not read as a time with a zone."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_NOTICE_TIME:
        return None
    try:
        moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def notice_fields(fields: dict) -> dict | None:
    """The fields of a `notice` payload, or None when they do not fit (docs/team-log.md, "Notices"). `type` is one of
    NOTICE_TYPES, `text` has 1 to MAX_NOTICE_TEXT code points, `posted_at` is the time of the first write, `ends_at` is
    an optional time after which the notice is no longer active, and `closed` is true when its author closed it. A
    reader takes null as an absent field."""
    kind, text = fields.get('type'), fields.get('text')
    if kind not in NOTICE_TYPES or not unicode_text(text) or not 0 < len(text) <= MAX_NOTICE_TEXT:
        return None
    posted = notice_time(fields.get('posted_at'))
    if posted is None:
        return None
    ends = fields.get('ends_at')
    if ends is not None and notice_time(ends) is None:
        return None
    closed = fields.get('closed')
    if closed is not None and type(closed) is not bool:
        return None
    return dict(type=kind, text=text, posted_at=posted, ends_at=notice_time(ends) if ends is not None else None,
                closed=bool(closed))


def seen_fields(fields: dict) -> dict | None:
    """The notices that a `seen` payload names, or None when it does not fit: a list of at most MAX_SEEN entry IDs."""
    notices = fields.get('notices')
    if not isinstance(notices, list) or len(notices) > MAX_SEEN or not all(entry_id(item) for item in notices):
        return None
    return dict(notices=list(dict.fromkeys(notices)))


def usage_day(value) -> dict | None:
    """One day of a `usage` payload with each number, or None when it does not fit: `day` is a date as 2026-11-22, each
    of USAGE_COUNTS is a whole number from 0 to MAX_USAGE_COUNT or absent (0), and `cost_usd` is a number from 0 to
    MAX_USAGE_COST or absent (0). A reader leaves other fields out."""
    if not isinstance(value, dict) or not isinstance(value.get('day'), str) or not USAGE_DAY.fullmatch(value['day']):
        return None
    try:
        datetime.strptime(value['day'], '%Y-%m-%d')
    except ValueError:
        return None
    day = {'day': value['day']}
    for field in USAGE_COUNTS:
        count = value.get(field, 0)
        if type(count) is not int or not 0 <= count <= MAX_USAGE_COUNT:
            return None
        day[field] = count
    cost = value.get('cost_usd', 0)
    if type(cost) not in (int, float) or not 0 <= cost <= MAX_USAGE_COST:
        return None
    day['cost_usd'] = float(cost)
    return day


def usage_fields(fields: dict) -> dict | None:
    """The days of a `usage` payload, the oldest first, or None when they do not fit (docs/team-log.md, "Usage"): a list
    of at most MAX_USAGE_DAYS days of usage_day, each date once, and `cost_known` true, false or absent."""
    days, known = fields.get('days'), fields.get('cost_known', False)
    if not isinstance(days, list) or len(days) > MAX_USAGE_DAYS or type(known) is not bool:
        return None
    checked = []
    for value in days:
        day = usage_day(value)
        if day is None:
            return None
        checked.append(day)
    if len({day['day'] for day in checked}) != len(checked):
        return None
    return dict(days=sorted(checked, key=lambda day: day['day']), cost_known=known)


def direct_fields(plaintext, to: str, page: bool = False) -> dict | None:
    """What a direct chat shows of the plaintext of a box, or None when it does not fit.

    The plaintext is one JSON object in UTF-8. `to` must name the member that the caller expects: this Mac for a
    message of another member, or the other member for an own message. `text` has 1 to MAX_TEXT code points of valid
    Unicode text, and `reply_to` is an entry ID or absent. A reader takes null as an absent field and ignores a field
    that it does not know.

    `bot` is the entry ID of the `bot` entry of a chat with an agent, or absent for a chat of two people. With `page`, the
    reader also takes the field `page`: the entry ID of the page that a message of the person is about. A reader
    ignores `page` in a box without `bot` and in a message of the Mac of the agent, so a person's Mac reads it only in
    an own message. `preview` is the link preview of preview_fields, or None. `ask` is the question of an agent for
    the person of the chat (team_asks.py), only in a box with `bot`, or None. `thread` is the conversation of a message
    with `bot` (an entry ID), and `answer` the option of an old question (before 2026-12-10) that a message of the
    person answers, or None. `by` is "coconut" in a box with `bot` that the Coconut agent of the writer's Mac wrote for
    its person (an older Mac), or None.
    """
    fields = box_fields(plaintext, to)
    if fields is None:
        return None
    text, reply_to = fields.get('text'), fields.get('reply_to')
    if not unicode_text(text) or not 0 < len(text) <= MAX_TEXT:
        return None
    agent = fields.get('bot')
    about = fields.get('page') if page and agent is not None else None
    if any(value is not None and not entry_id(value) for value in (reply_to, agent, about)):
        return None
    thread, answer = (fields.get('thread'), fields.get('answer')) if agent is not None else (None, None)
    return dict(text=text, reply_to=reply_to, bot=agent, page=about, preview=preview_fields(fields.get('preview'), text),
                ask=ask_fields(fields.get('ask')) if agent is not None else None,
                thread=thread if entry_id(thread) else None,
                answer=answer if unicode_text(answer) and 0 < len(answer) <= MAX_TEXT else None,
                by='coconut' if agent is not None and fields.get('by') == 'coconut' else None)


def thread_key(row: dict) -> str | None:
    """The conversation of a stored direct message for direct_read_position: None for a chat of two people, an empty
    text for the original conversation of a chat with an agent."""
    return None if row['bot'] is None else row['thread'] or ''


def box_fields(plaintext, to: str) -> dict | None:
    """The JSON object of the plaintext of a box when its `to` names `to`, else None."""
    try:
        fields = json.loads(bytes(plaintext).decode('utf-8'))
    except (TypeError, ValueError, RecursionError):
        return None
    return fields if isinstance(fields, dict) and isinstance(fields.get('to'), str) and fields['to'] == to else None


def reaction_views(reactions: list[tuple[str, str]], own: str) -> list[dict]:
    """The `reactions` of a message for the app: one item for each emoji with a member, in the order of REACTIONS.
    `reactions` are (emoji, member ID) in the order of the log. `mine` is true when `own`, the member of this Mac, is
    one of the members."""
    members: dict[str, list[str]] = {}
    for emoji, member in reactions:
        members.setdefault(emoji, []).append(member)
    return [{'emoji': emoji, 'members': members[emoji], 'mine': own in members[emoji]}
            for emoji in REACTIONS if emoji in members]


def remove_fields(fields: dict) -> dict | None:
    """The member that a `remove` payload takes out of the space, and its name, or None when a field does not fit.

    `member` is a member ID: 64 lowercase hex characters. `name` is the last name that the admin's Mac showed for that
    member, for the history. A reader does not need it, so a name that does not fit hides no removal.
    """
    member, name = fields.get('member'), fields.get('name')
    if not isinstance(member, str) or not HEX64.fullmatch(member):
        return None
    return dict(member=member, name=name if unicode_text(name) and 0 < len(name) <= MEMBER_LIMITS['name'] else None)


def agreement_key(value) -> bool:
    """True when a value is a public agreement key: 32 bytes as unpadded base64url, in the one text of these bytes (the
    unused bits of the last character are zero)."""
    if not isinstance(value, str) or not AGREEMENT.fullmatch(value):
        return False
    return base64.urlsafe_b64encode(base64.urlsafe_b64decode(value + '=')).decode().rstrip('=') == value


def same_fields(payload: str, fields: dict) -> bool:
    """True when the payload of the store has the same fields as `fields`, each field but `rev` and `at`."""
    stored = json.loads(payload)
    return {name: value for name, value in stored.items() if name not in ('rev', 'at')} == {
        name: value for name, value in fields.items() if name not in ('rev', 'at')}


def key_fields(fields: dict, epoch) -> dict | None:
    """The new epoch, the agreement key of the admin and the boxes of a `key` payload, or None when a field does not
    fit (docs/team-log.md, "Key change").

    `epoch` is the epoch of the body. The new epoch is the next one. `boxes` maps at most MAX_BOXES member IDs to the
    box of each, as text. A box that does not open is a matter for its own member only, so this check does not read a
    box.
    """
    new, agreement, boxes = fields.get('epoch'), fields.get('agreement'), fields.get('boxes')
    if type(epoch) is not int or type(new) is not int or new != epoch + 1 or new > MAX_EPOCH:
        return None
    if not agreement_key(agreement) or not isinstance(boxes, dict) or len(boxes) > MAX_BOXES:
        return None
    if not all(HEX64.fullmatch(member) and isinstance(box, str) and 0 < len(box) <= MAX_BOX
               for member, box in boxes.items()):
        return None
    return dict(epoch=new, agreement=agreement, boxes=boxes)


SHOWN = {'member': member_fields, 'bot': bot_fields, 'page': page_fields, 'remove': remove_fields, 'file': piece_fields,
         'notice': notice_fields, 'seen': seen_fields, 'usage': usage_fields}


def same_name(first: str, second: str) -> bool:
    """True when two names are the same for a person: equal after Unicode normalization to NFC and casefold().

    The limit: casefold() does not join each letter with its other case. About 11 letters, for example some letters
    with a title case of their own, stay different from their other case here."""
    return unicodedata.normalize('NFC', first).casefold() == unicodedata.normalize('NFC', second).casefold()


def stored_fields(kind: str, payload: str | bytes) -> dict | None:
    """The checked fields of a kept entry of this kind, as read_entry finds them for `accept`. None for a payload that
    does not read, has another kind, or has fields that do not fit. No payload makes it raise."""
    try:
        opened = read_entry({'epoch': 0, 'payload': payload.encode() if isinstance(payload, str) else payload})
    except Exception:
        return None
    return opened['shown'] if opened['read'] and opened['read'][1]['kind'] == kind else None


def read_entry(opened: dict) -> dict:
    """The first part of the reading rules for one entry: the work that needs no database.

    It reads the payload (rule 2), and for a `member`, `bot`, `page`, `message`, `remove`, `erase`, `typing`, `chat`,
    `reaction`, `file` or `key` entry it checks the fields that the store uses. The check of a `file` entry decodes
    its bytes here. The page rules run an HTML parser on up to 512 KiB that another member wrote, so a
    caller runs this part before its transaction and without the lock of the service. A page that is slow to check then slows only the
    sync thread. The result is `opened` with `read` (the text and the fields of the payload, or None) and `shown`
    (the checked fields, or None). TeamStore.accept is the second part.
    """
    if opened.get('error'):
        return opened
    payload = read_payload(opened.get('payload'))
    check = SHOWN.get(payload[1]['kind']) if payload else None
    if payload and payload[1]['kind'] == 'key':
        # The new epoch of a `key` entry follows the epoch of its body.
        def check(fields):
            return key_fields(fields, opened.get('epoch'))
    shown = None
    if check:
        try:
            shown = check(payload[1])
        except Exception:
            # A check that fails is the rule of an entry that does not fit: the entry stays in the store and shows
            # nothing, and its bytes stay for a later version of Coconuts.
            log.exception('coconut.team_log: the check of a %s entry failed, so the entry shows nothing.',
                          payload[1]['kind'])
    return dict(opened, read=payload, shown=shown)


class TeamStore:
    # True with the phones of the members on (team_phones.py): then `team_directs` also holds the chats of phone
    # members, which are on this Mac only.
    phones = False
    # True while the store has the tables of the group chats of phone members (team_groups.py).
    groups = False

    def __init__(self, db):
        self.db = db
        # The spaces whose Library rows `accept` changed, and the spaces whose members or space agents it changed. TeamSync
        # tells the phone and empties each set.
        self.touched: set[str] = set()
        self.changed: set[str] = set()
        # The service sets `answers` (team_turns.py): its agents answer in the direct chats. `triggered` has the
        # spaces with a new trigger, and TeamSync wakes the turns. The clock is the wall clock, as the `at` of the relay.
        self.answers = False
        self.triggered: set[str] = set()
        # The direct chats that `accept` changed, as (space, other member), and the fresh direct messages of the other
        # members by space (_note_direct_fresh). TeamSync tells the phone and empties both.
        self.directed: set[tuple[str, str]] = set()
        # The direct chats with an agent that `accept` changed, as (space, entry ID of the `bot` entry).
        self.bot_directed: set[tuple[str, str]] = set()
        self.fresh_directs: dict[str, list[str]] = {}
        # The fresh notices of the other members by space (_note_notice_fresh). TeamSync gives them to the push code.
        self.fresh_notices: dict[str, list[str]] = {}
        self.clock = time.time

    def migrate(self) -> None:
        """Add the columns that a store of an older version lacks. A space of that version has its notifications on.
        The marks of a `bot` row and a `member` row come from their kept entries (_read_marks_again). The tables of the
        Team chat get their columns too, so a store of any version has one form, but no pass reads their entries
        again: a space has no chat of people since 2026-12-04."""
        if 'open' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_bots)')}:
            self.db.execute('ALTER TABLE team_bots ADD COLUMN open INTEGER NOT NULL DEFAULT 0')
        if 'bot_only' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_members)')}:
            self.db.execute('ALTER TABLE team_members ADD COLUMN bot_only INTEGER NOT NULL DEFAULT 0')
        room_columns = {row[1] for row in self.db.execute('PRAGMA table_info(team_rooms)')}
        # NULL keeps the folder choice of an older or joined space. A new local space waits for its agent.
        if 'layout_agent' not in room_columns:
            self.db.execute('ALTER TABLE team_rooms ADD COLUMN layout_agent TEXT')
        if 'notifications' not in room_columns:
            self.db.execute('ALTER TABLE team_rooms ADD COLUMN notifications INTEGER NOT NULL DEFAULT 1')
        if 'direct' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_members)')}:
            self.db.execute('ALTER TABLE team_members ADD COLUMN direct INTEGER NOT NULL DEFAULT 0')
        # Each body of an older version has epoch 0, because no Mac changed a space key before this column.
        if 'epoch' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_entries)')}:
            self.db.execute('ALTER TABLE team_entries ADD COLUMN epoch INTEGER NOT NULL DEFAULT 0')
        for column in ('chat', 'thread', 'files'):
            if column not in {row[1] for row in self.db.execute('PRAGMA table_info(team_messages)')}:
                self.db.execute(f'ALTER TABLE team_messages ADD COLUMN {column} TEXT')
        # A `bot` row of an older version gets its mark `direct` from its kept entry (_read_marks_again).
        if 'direct' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_bots)')}:
            self.db.execute('ALTER TABLE team_bots ADD COLUMN direct INTEGER NOT NULL DEFAULT 0')
        # Each direct message of an older version is a message of a chat of two people.
        columns = {row[1] for row in self.db.execute('PRAGMA table_info(team_directs)')}
        # `ask` is the question of an agent as JSON (team_asks.py). No older version wrote one in a box.
        # `thread` and `answer` are the conversation and the chosen option of a message of a chat with an agent.
        for column in ('bot', 'page', 'ask', 'thread', 'answer'):
            if column not in columns:
                self.db.execute(f'ALTER TABLE team_directs ADD COLUMN {column} TEXT')
        # One index on the space, the member, the agent and `first` gives a page, the unread count and the newest message
        # of each direct chat. It takes the place of the index of an older version without the agent.
        self.db.execute('DROP INDEX IF EXISTS team_directs_order')
        self.db.execute('CREATE INDEX IF NOT EXISTS team_directs_chat ON team_directs (room, member, bot, first)')
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_reactions'").fetchone():
            self.db.execute(REACTIONS_TABLE)
            self.db.execute(REACTIONS_INDEX)
        # The link preview of a message as JSON (preview_fields), or null. Only `migrate` adds the column, also to a new
        # store. No version before this column writes a preview, so no stored entry needs a second read: a preview
        # that another Mac wrote before this Mac had the column stays out until an edit of its message.
        for table in ('team_messages', 'team_directs'):
            if 'preview' not in {row[1] for row in self.db.execute(f'PRAGMA table_info({table})')}:
                self.db.execute(f'ALTER TABLE {table} ADD COLUMN preview TEXT')
        self.db.execute("INSERT INTO team_marks (mark) SELECT ? || strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE NOT EXISTS "
                        '(SELECT 1 FROM team_marks WHERE substr(mark, 1, 11)=?)', (WORDS_MARK, WORDS_MARK))
        columns ={row[1] for row in self.db.execute('PRAGMA table_info(team_messages)')}
        for column, kind in (('alert_type', 'TEXT'), ('alert_level', 'TEXT'), ('alert_key', 'TEXT'),
                             ('alert_resolved', 'INTEGER')):
            if column not in columns:
                self.db.execute(f'ALTER TABLE team_messages ADD COLUMN {column} {kind}')
        if 'runs' not in {row[1] for row in self.db.execute('PRAGMA table_info(team_triggers)')}:
            self.db.execute('ALTER TABLE team_triggers ADD COLUMN runs INTEGER NOT NULL DEFAULT 0')
        # A trigger that an older version started had one run. This version counts each run as it starts it, so the
        # update is safe at each start, also after a stop between the two statements.
        self.db.execute('UPDATE team_triggers SET runs=1 WHERE started=1 AND runs=0')
        self._read_marks_again()

    def _read_marks_again(self) -> None:
        """Set `bot_only` and `direct` of each member row, and `open` and `direct` of each agent row, from the kept entry
        of the row. The mark `direct` of a member and the mark `direct` of an agent have the same name, so each kind of row
        reads its own fields: member_fields for a member row, bot_fields for an agent row.

        A service of an older version kept the entries with their marks in rows without a column for a mark, and each
        column came with the value 0. The other Mac does not write its entry again, so without this step a team-only
        Mac shows as a person, and its agents as agents that answer nobody.

        The step is a best effort: it must never stop or slow a start. Each error ends it with one log line, and the
        next start tries again. It reads one row at a time, each payload as bytes, so one damaged row does not stop the
        read. It reads each payload with `stored_fields`, the reader of `accept`, and no JSON function of SQLite: such
        a function refuses some JSON that Python reads. A row whose entry does not read, or is over MAX_MARK_PAYLOAD
        bytes, keeps its marks with a log line. So does a row without its kept entry. Only when a row is wrong does it
        write, and it waits at most MARK_WAIT_MS for the write lock.

        The space of a corrected row goes into `changed`, and into `team_marks` in the same savepoint, so the event for
        the phone (`corrected_rooms`) is not lost when the service stops before it can send it."""
        try:
            changes = self._wrong_marks()
            if changes:
                with self.short_wait():
                    self._write_marks(changes)
                self.changed.update(space for _, space, _, _ in changes)
        except Exception as error:
            log.warning('coconut.team_log: the start did not read the marks of the members and bots again (%s). The '
                        'next start tries again.', type(error).__name__)

    def _wrong_marks(self) -> list[tuple[str, str, str, tuple[int, int]]]:
        """Each member row and agent row whose marks differ from its kept entry: (kind, space, key, marks). The key is the
        member ID of a member row and the entry ID of an agent row: the primary key of the row in its space.

        CROSS JOIN keeps the order of the tables: SQLite walks the few rows of the members and agents and finds each entry
        by its key. It does not walk each entry of the store."""
        blob = 'CAST(e.payload AS BLOB)'
        read = f'length({blob}), CASE WHEN length({blob}) <= {MAX_MARK_PAYLOAD} THEN {blob} END'
        cursor = self.db.execute(f"""SELECT 'member', m.room, m.entry, m.member, m.bot_only, m.direct, {read}
                FROM team_members m CROSS JOIN team_entries e ON e.room=m.room AND e.id=m.entry AND e.kind='member'
            UNION ALL SELECT 'bot', b.room, b.entry, b.entry, b.open, b.direct, {read}
                FROM team_bots b CROSS JOIN team_entries e ON e.room=b.room AND e.id=b.entry AND e.kind='bot'""")
        changes = []
        for kind, space, entry, key, first, second, size, payload in cursor:
            fields = stored_fields(kind, payload) if payload is not None else None
            if fields is None:
                log.warning('coconut.team_log room %s: the kept %s entry %s (%d bytes) does not read, so its row keeps '
                            'its marks.', space[:8], kind, entry[:8], size or 0)
                continue
            marks = (int(fields['bot_only']), int(fields['direct'])) if kind == 'member' else (int(fields['open']), int(fields['direct']))
            if marks != (first, second):
                changes.append((kind, space, key, marks))
        return changes

    def _write_marks(self, changes: list[tuple[str, str, str, tuple[int, int]]]) -> None:
        self.db.execute('SAVEPOINT team_marks_again')
        try:
            for kind, space, key, (first, second) in changes:
                if kind == 'member':
                    self.db.execute('UPDATE team_members SET bot_only=?, direct=? WHERE room=? AND member=?',
                                    (first, second, space, key))
                else:
                    self.db.execute('UPDATE team_bots SET open=?, direct=? WHERE room=? AND entry=?',
                                    (first, second, space, key))
            self.db.executemany('INSERT OR IGNORE INTO team_marks (mark) VALUES (?)',
                                [(CORRECTED_MARK + space,) for space in {space for _, space, _, _ in changes}])
        except BaseException:
            self.db.execute('ROLLBACK TO team_marks_again')
            self.db.execute('RELEASE team_marks_again')
            raise
        self.db.execute('RELEASE team_marks_again')

    @contextmanager
    def short_wait(self):
        """Wait at most MARK_WAIT_MS for a lock of another connection, then give the old bound back."""
        before = self.db.execute('PRAGMA busy_timeout').fetchone()[0]
        self.db.execute(f'PRAGMA busy_timeout={MARK_WAIT_MS}')
        try:
            yield
        finally:
            self.db.execute(f'PRAGMA busy_timeout={int(before)}')

    def corrected_waiting(self) -> bool:
        """True when a corrected space waits for its event. A read only: it takes no lock."""
        return self.db.execute('SELECT 1 FROM team_marks WHERE substr(mark, 1, ?)=? LIMIT 1',
                               (len(CORRECTED_MARK), CORRECTED_MARK)).fetchone() is not None

    def corrected_rooms(self) -> list[str]:
        """The spaces whose rows _read_marks_again corrected and whose event did not go out yet. The marks go, and each
        space that this Mac still has goes into `changed`. The caller holds the transaction and tells the phone."""
        marks = [row[0] for row in self.db.execute('SELECT mark FROM team_marks WHERE substr(mark, 1, ?)=?',
                                                   (len(CORRECTED_MARK), CORRECTED_MARK))]
        self.db.executemany('DELETE FROM team_marks WHERE mark=?', [(mark,) for mark in marks])
        spaces = sorted(space for space in (mark[len(CORRECTED_MARK):] for mark in marks) if self.room(space))
        self.changed.update(spaces)
        return spaces

    def _rows(self, fields, query, values=()) -> list[dict]:
        return [dict(zip(fields, row)) for row in self.db.execute(query, values).fetchall()]

    # Spaces

    def rooms(self) -> list[dict]:
        return self._rows(ROOM_FIELDS, f'SELECT {", ".join(ROOM_FIELDS)} FROM team_rooms ORDER BY created_at, room')

    def room(self, room: str) -> dict | None:
        rows = self._rows(ROOM_FIELDS, f'SELECT {", ".join(ROOM_FIELDS)} FROM team_rooms WHERE room=?', (room,))
        return rows[0] if rows else None

    def add_room(self, **fields) -> None:
        self.db.execute(f'INSERT INTO team_rooms ({", ".join(fields)}) VALUES ({", ".join("?" * len(fields))})',
                        tuple(fields.values()))

    def update_room(self, room: str, **fields) -> None:
        self.db.execute(f'UPDATE team_rooms SET {", ".join(name + "=?" for name in fields)} WHERE room=?',
                        (*fields.values(), room))

    def remove_room(self, room: str) -> None:
        """Delete the space with its members, its entries and its pending bodies. On a Mac that ever had the
        phones of its members (team_phones.py), also the phone members of the space, their devices and their codes, also
        while the setting is off: a phone never reaches a space again that this Mac joins again."""
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='team_phones'").fetchone():
            # The push rows of those devices too (team_phone_push.py), before the devices go.
            for (table,) in self.db.execute("SELECT name FROM sqlite_master WHERE name IN ('push_devices', "
                                            "'push_routes', 'push_schedules')").fetchall():
                self.db.execute(f'''DELETE FROM {table} WHERE device_id IN (SELECT id FROM devices WHERE member IN
                    (SELECT member FROM team_phones WHERE room=?))''', (room,))
            for table in ('devices', 'pairing'):
                self.db.execute(f'DELETE FROM {table} WHERE member IN (SELECT member FROM team_phones WHERE room=?)',
                                (room,))
            self.db.execute('DELETE FROM team_phones WHERE room=?', (room,))
            # Their group chats too (team_groups.py).
            from .team_groups import remove_room
            remove_room(self.db, room)
        for table in TABLES:
            self.db.execute(f'DELETE FROM {table} WHERE room=?', (room,))

    # Entries and members

    def entry(self, room: str, entry: str) -> dict | None:
        rows = self._rows(ENTRY_FIELDS, f'SELECT {", ".join(ENTRY_FIELDS)} FROM team_entries WHERE room=? AND id=?',
                          (room, entry))
        return rows[0] if rows else None

    def members(self, room: str) -> list[dict]:
        """The members of the space in the order of their first `member` entry."""
        return self._rows(MEMBER_FIELDS, f'''SELECT {", ".join("m." + name for name in MEMBER_FIELDS)}
            FROM team_members m JOIN team_entries e ON e.room=m.room AND e.id=m.entry
            WHERE m.room=? ORDER BY e.first, m.member''', (room,))

    def member(self, room: str, member: str) -> dict | None:
        rows = self._rows(MEMBER_FIELDS, f'SELECT {", ".join(MEMBER_FIELDS)} FROM team_members WHERE room=? AND member=?',
                          (room, member))
        return rows[0] if rows else None

    def counts(self, room: str) -> tuple[int, int]:
        """How many entries the store has for the space, and how many bodies wait."""
        entries = self.db.execute('SELECT COUNT(*) FROM team_entries WHERE room=?', (room,)).fetchone()[0]
        pending = self.db.execute('SELECT COUNT(*) FROM team_pending WHERE room=?', (room,)).fetchone()[0]
        return entries, pending

    def pending(self, room: str, after: int = 0, limit: int = 32) -> list[dict]:
        """The next bodies that wait, in the order of the log. A body can have 1 MiB, so a caller reads a few."""
        return self._rows(PENDING_FIELDS, f'''SELECT {", ".join(PENDING_FIELDS)} FROM team_pending
            WHERE room=? AND seq>? ORDER BY seq LIMIT ?''', (room, after, limit))

    def drop_pending(self, room: str, entry: str) -> None:
        self.db.execute('DELETE FROM team_pending WHERE room=? AND id=?', (room, entry))

    def accept(self, room: dict, entry: dict, opened: dict, first_epoch: int = 0) -> tuple[str, str | None]:
        """Apply the "Rules for a Mac that reads an entry" of docs/team-log.md to one entry.

        `room` is the row of the space. `entry` has the fields that the relay keeps: seq, first, id, member, at, kept,
        and body as bytes. `opened` is the answer of the helper for the body after read_entry: `epoch`, `read` and
        `shown`, or `error`. read_entry does each check of the text, so this part only applies the rules that need
        the store, and a caller holds its transaction for a short time.
        `first_epoch` is the first epoch for which this Mac has a space key. The result is what happened to the
        entry, and the reason when the entry did not go into the store.
        """
        error = opened.get('error')
        # Rule 1. A later version can have another form, so the Mac keeps the bytes until an update of Coconuts.
        if error == 'unknown_version':
            return self._keep(room, entry, 'version')
        if error == 'unknown_epoch':
            # The Mac has no space key for the epoch. A key of an epoch before its first one never comes: a member
            # that joins later cannot read earlier epochs. The key of a later epoch comes in a `key` entry.
            epoch = opened.get('epoch')
            if type(epoch) is int and epoch < first_epoch:
                return SKIPPED, 'epoch'
            return self._keep(room, entry, 'epoch')
        # Rule 2. The seal or the signature failed, or the bytes are not a body.
        if error:
            return DROPPED, str(error)
        if opened['read'] is None:
            return DROPPED, 'payload'
        text, fields = opened['read']
        shown = opened['shown']
        # Rule 3. Only the member of an entry replaces it, and only with a higher `rev`.
        existing = self.entry(room['room'], entry['id'])
        if existing:
            if existing['seq'] == entry['seq']:
                if existing['at'] != entry['at']:
                    self._relay_time(room['room'], existing, entry['at'])
                return SAME, None
            if existing['member'] != entry['member']:
                return REFUSED, 'member'
            if fields['rev'] <= existing['rev']:
                return REFUSED, 'rev'
        # Rule 4. The admin is the member that the welcome names.
        if fields['kind'] in ADMIN_KINDS and entry['member'] != room['admin']:
            return REFUSED, 'admin'
        # A `key` entry that does not fit never gives a key, so the store does not keep it (TeamEpochs reads the rest).
        if fields['kind'] == 'key' and shown is None:
            return REFUSED, 'key'
        # Rule 5. An entry of an unknown kind goes into the store as each other entry, and nothing reads it.
        self.db.execute('''INSERT INTO team_entries (room, id, seq, first, member, kind, rev, at, kept, payload, epoch)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (room, id) DO UPDATE SET seq=excluded.seq,
            first=excluded.first, kind=excluded.kind, rev=excluded.rev, at=excluded.at, kept=excluded.kept,
            payload=excluded.payload, epoch=excluded.epoch''',
                        (room['room'], entry['id'], entry['seq'], entry['first'], entry['member'], fields['kind'],
                         fields['rev'], entry['at'], int(bool(entry['kept'])), text, opened['epoch']))
        # The relay keeps only the newest write of an entry ID, so an earlier body that waits is gone there.
        self.db.execute('DELETE FROM team_pending WHERE room=? AND id=? AND seq<=?',
                        (room['room'], entry['id'], entry['seq']))
        # A Mac writes its kept entries again with the space key of a new epoch (TeamEpochs). Such a write has the
        # fields of the write that the store has, and it changes nothing that a person sees: the rows, the times and
        # the names stay, and no event goes to the phone. Only the version of a page, the `rev`, moves.
        if existing and existing['kind'] == fields['kind'] and fields['kind'] in WRITTEN_AGAIN and same_fields(
                existing['payload'], fields):
            if fields['kind'] == 'page':
                self.db.execute('UPDATE team_pages SET rev=? WHERE room=? AND entry=?',
                                (fields['rev'], room['room'], entry['id']))
            return STORED, None
        kinds = {fields['kind'], existing['kind'] if existing else None}
        other = entry['member'] != room['member']
        # A space has no chat of people since 2026-12-04. So an entry of the Team chat or of a named chat (`message`,
        # `chat`, `member_chat`, `erase`, `reaction`, `typing`, `file`) of an older Mac goes into the store as an entry
        # of an unknown kind (rule 5): nothing shows it, and the sync position moves on.
        # A direct message shows only with `direct`: what TeamSync found in its box before the transaction. A write
        # without it, for example a box that no longer opens, or a `delete` over it, removes the message.
        if 'direct' in kinds:
            self._direct_changed(room['room'], self._show_direct(
                room['room'], entry, fields['rev'], opened.get('direct') if fields['kind'] == 'direct' else None))
            # A new write or a `delete` ends the wait of an earlier write. A new write that must wait waits again.
            self.db.execute('DELETE FROM team_direct_waits WHERE room=? AND entry=?', (room['room'], entry['id']))
            if fields['kind'] == 'direct' and opened.get('wait'):
                self.db.execute('INSERT INTO team_direct_waits (room, entry) VALUES (?, ?)', (room['room'], entry['id']))
        # The box of a `direct` entry is never a reaction for this Mac (TeamSync._team_open_boxes), so each write over the
        # entry of a reaction takes the reaction back.
        if 'direct' in kinds:
            self._show_reaction(room['room'], entry, None)
        # A trigger is the first write of a direct message of another member to an agent of this Mac. A later write is an
        # edit, and a message that waited for its key is history. A message of the Team chat or of a named chat starts
        # no turn: a space has no such chat since 2026-12-04, and agents of different Macs no longer write there.
        if (self.answers and existing is None and other and fields['kind'] == 'direct' and fields['rev'] == 1
                and opened.get('direct')):
            self._queue_direct_trigger(room, entry, opened['direct'])
        # A notice, or the notices that a member has seen, changes the board of the space. Both are read from the store
        # each time (notices, seen), so they keep no table of their own.
        if kinds & {'notice', 'seen'}:
            self.changed.add(room['room'])
        # A `remove` entry of the admin takes a member out. Rule 4 checked the writer above.
        if 'remove' in kinds:
            self._show_removal(room, entry, shown if fields['kind'] == 'remove' else None)
        if 'member' in kinds:
            self.show_member(room['room'], entry['member'], (entry['id'], shown) if fields['kind'] == 'member' else None)
            if not other and fields['kind'] == 'member':
                if shown:
                    self._follow_profile(room['room'], shown)
                # The chat of a Mac that joins starts at its own `member` entry, so the history before the join does
                # not count as unread. A later write of the entry keeps its `first`, and the position only moves on.
                self.db.execute('INSERT OR IGNORE INTO team_reads (room, first) VALUES (?, ?)',
                                (room['room'], entry['first']))
            # The Library shows an agent only while its member is in the list, and it names that member.
            if other and self.db.execute('SELECT 1 FROM team_bots WHERE room=? AND member=? LIMIT 1',
                                         (room['room'], entry['member'])).fetchone():
                self.touched.add(room['room'])
        # The Space screen shows the agents of the other members. It takes the own agents from the shares of this Mac.
        if other and 'bot' in kinds:
            self.changed.add(room['room'])
        # The rows of the own entries keep the form that the publish step compares (see `written`). The Library
        # leaves them out: the Mac that wrote a page has the page already.
        if kinds & {'bot', 'page'}:
            if fields['kind'] == 'bot':
                self._show_agent(room['room'], entry, fields if not other else shown)
            elif fields['kind'] == 'page':
                self._show_page(room['room'], entry, fields, shown, other)
            else:
                for table in ('team_bots', 'team_pages'):
                    self.db.execute(f'DELETE FROM {table} WHERE room=? AND entry=?', (room['room'], entry['id']))
            if other:
                self.touched.add(room['room'])
        # The last step, so a failure of an earlier step leaves no note of an entry that the savepoint takes back.
        if existing is None and fields['kind'] == 'direct' and fields['rev'] == 1 and other and opened.get('direct'):
            self._note_direct_fresh(room, entry)
        if existing is None and fields['kind'] == 'notice' and other and shown:
            self._note_notice_fresh(room, entry)
        return STORED, None

    def _follow_profile(self, space: str, shown: dict) -> None:
        """Make the saved profile of this Mac equal to its newest accepted `member` entry.

        The log is the one source of truth for what the space sees. A write of a new name can reach the relay without
        an answer, and the sync then reads it back. Without this step, the saved profile would keep the old name, and
        a later change of one field or a new `member` entry after a loss (TeamSync._team_announce) would write the
        old name again. The entry ID and the agreement key stay: this Mac made them.
        """
        row = self.db.execute('SELECT profile FROM team_rooms WHERE room=?', (space,)).fetchone()
        profile = json.loads(row[0])
        followed = dict(profile, **{name: shown[name] for name in MEMBER_LIMITS})
        if followed != profile:
            self.update_room(space, profile=json.dumps(followed))

    def _keep(self, space: dict, entry: dict, reason: str) -> tuple[str, str | None]:
        """Keep the bytes of a body that the Mac cannot open yet. One entry ID keeps its newest write."""
        existing = self.entry(space['room'], entry['id'])
        if existing and existing['seq'] >= entry['seq']:
            return SAME, None
        self.db.execute('''INSERT INTO team_pending (room, id, seq, first, member, at, kept, body, reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (room, id) DO UPDATE SET seq=excluded.seq,
            first=excluded.first, member=excluded.member, at=excluded.at, kept=excluded.kept, body=excluded.body,
            reason=excluded.reason WHERE excluded.seq >= team_pending.seq''',
                        (space['room'], entry['id'], entry['seq'], entry['first'], entry['member'], entry['at'],
                         int(bool(entry['kept'])), entry['body'], reason))
        return PENDING, reason

    def show_member(self, room: str, member: str, known: tuple[str, dict | None] | None = None) -> None:
        """Set the row of a member from its `member` entries: the newest one with fields that fit, or no row.

        A member has one `member` entry. When it wrote more, the one with the highest `seq` counts, so each Mac
        shows the same member. A `delete` over that entry takes the member out of the list. `known` is the entry ID
        and the fields that read_entry found for the entry of the caller, so the store does not parse it again.
        A row that changes puts the space into `changed`, so a new write of the same profile adds no event.
        """
        before = self.member(room, member)
        self._show_member(room, member, known)
        if self.member(room, member) != before:
            self.changed.add(room)

    def _show_member(self, space: str, member: str, known: tuple[str, dict | None] | None) -> None:
        if self.removed(space, member):
            # A `remove` entry of the admin took the member out. A `member` entry of the store, or a later one, does
            # not bring it back.
            self.db.execute('DELETE FROM team_members WHERE room=? AND member=?', (space, member))
            return
        rows = self.db.execute("SELECT id FROM team_entries WHERE room=? AND member=? AND kind='member' "
                               'ORDER BY seq DESC', (space, member)).fetchall()
        for (entry,) in rows:
            if known and known[0] == entry:
                fields = known[1]
            else:
                payload = self.db.execute('SELECT payload FROM team_entries WHERE room=? AND id=?', (space, entry))
                fields = stored_fields('member', payload.fetchone()[0])
            if fields:
                self.db.execute('''INSERT INTO team_members (room, member, name, avatar, color, agreement, entry,
                    bot_only, direct) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (room, member) DO UPDATE SET
                    name=excluded.name, avatar=excluded.avatar, color=excluded.color, agreement=excluded.agreement,
                    entry=excluded.entry, bot_only=excluded.bot_only, direct=excluded.direct''',
                                (space, member, fields['name'], fields['avatar'], fields['color'], fields['agreement'], entry,
                                 int(fields.get('bot_only') is True), int(fields.get('direct') is True)))
                # A member has one name: the one of the entry that the list shows.
                if self.db.execute("DELETE FROM team_names WHERE room=? AND member=? AND kind='member' AND entry!=?",
                                   (space, member, entry)).rowcount:
                    self._names_changed(space, member)
                self._name(space, entry, member, 'member', fields['name'])
                return
        self.db.execute('DELETE FROM team_members WHERE room=? AND member=?', (space, member))

    def notices(self, room: str) -> list[dict]:
        """The notices of the space that fit, the newest first: `entry`, `member` (the author), `first`, the time of the
        newest write in `updated_at`, and the fields of notice_fields."""
        rows = self.db.execute("SELECT id, member, first, at, payload FROM team_entries WHERE room=? AND kind='notice' "
                               'ORDER BY first DESC', (room,)).fetchall()
        notices = []
        for entry, member, first, at, payload in rows:
            fields = stored_fields('notice', payload)
            if fields is not None:
                notices.append(dict(fields, entry=entry, member=member, first=first, updated_at=relay_time(at)))
        return notices

    def seen(self, room: str) -> dict[str, set[str]]:
        """The notices that each member has seen, by member: the newest `seen` entry of each member counts."""
        seen: dict[str, set[str]] = {}
        for member, payload in self.db.execute(
                "SELECT member, payload FROM team_entries WHERE room=? AND kind='seen' ORDER BY seq", (room,)):
            fields = stored_fields('seen', payload)
            if fields is not None:
                seen[member] = set(fields['notices'])
        return seen

    def _show_removal(self, space: dict, entry: dict, removal: dict | None) -> None:
        """Apply a `remove` entry of the admin, or a write over one (docs/team-log.md, "Member removal").

        `removal` is what read_entry found valid, or None for an entry that does not fit and for a write of another kind
        over a `remove` entry. The relay deleted the kept entries of the removed member, and no `delete` entry comes for
        them, so this entry is the only sign. The member leaves the member list, so its agents, its pages and the Library
        rows of these hide by the rules that exist. Its names in `team_names` stay for the history, and a direct chat
        with it becomes read-only. A turn of its message checks the member list.

        A removal of the admin or of this Mac changes nothing: the admin cannot be removed, and the relay tells this
        Mac by a refusal of its token.
        """
        room_id = space['room']
        members = {row[0] for row in self.db.execute('SELECT member FROM team_removed WHERE room=? AND entry=?',
                                                      (room_id, entry['id']))}
        self.db.execute('DELETE FROM team_removed WHERE room=? AND entry=?', (room_id, entry['id']))
        if removal is not None and removal['member'] not in (space['admin'], space['member']):
            self.db.execute('INSERT OR REPLACE INTO team_removed (room, member, entry) VALUES (?, ?, ?)',
                            (room_id, removal['member'], entry['id']))
            members.add(removal['member'])
            # The turn thread checks each waiting and running turn, and stops the turn of a member that is out.
            self.triggered.add(room_id)
            # A Mac that reads the space after the removal gets no `member` entry of the member, because the relay
            # deleted it, but it gets the messages. The name of the entry names them. A name that this Mac showed wins.
            name = removal['name']
            if name is not None and self.last_name(room_id, removal['member']) is None:
                self._name(room_id, entry['id'], removal['member'], 'member', name)
        for member in sorted(members):
            self.show_member(room_id, member)
            # The Library shows an agent only while its member is in the list.
            if self.db.execute('SELECT 1 FROM team_bots WHERE room=? AND member=? LIMIT 1', (room_id, member)).fetchone():
                self.touched.add(room_id)

    def removed(self, room: str, member: str) -> bool:
        """True when a `remove` entry of the admin took the member out of the space."""
        return self.db.execute('SELECT 1 FROM team_removed WHERE room=? AND member=?', (room, member)).fetchone() is not None

    def last_name(self, room: str, member: str) -> str | None:
        """The last name that the store showed for a member, also after it left (team_names)."""
        row = self.db.execute("SELECT name FROM team_names WHERE room=? AND member=? AND kind='member' LIMIT 1",
                              (room, member)).fetchone()
        return row[0] if row else None

    # The key change

    def key_change_due(self, room: str) -> bool:
        """True when the space has a `remove` entry that is newer than its newest `key` entry, or a `remove` entry and no
        `key` entry. Only the admin writes both kinds (rule 4). `first` gives the order, because a `key` entry that the
        admin writes again for a member that it missed (TeamEpochs) gets a new `seq` and keeps its `first`."""
        return bool(self.db.execute('''SELECT (SELECT MAX(first) FROM team_entries WHERE room=? AND kind='remove')
            > COALESCE((SELECT MAX(first) FROM team_entries WHERE room=? AND kind='key'), 0)''',
                                    (room, room)).fetchone()[0])

    def key_changes(self, room: str, after: int) -> list[dict]:
        """The `key` entries of the space for an epoch after `after`, in the order of the epochs: `entry`, `seq`,
        `epoch`, `agreement` (the public agreement key of the admin) and `boxes`. For one epoch, only the newest write
        counts. `accept` keeps only a `key` entry whose fields fit."""
        changes = {}
        rows = self.db.execute("SELECT id, seq, payload FROM team_entries WHERE room=? AND kind='key' ORDER BY seq",
                               (room,))
        for entry, seq, payload in rows:
            fields = json.loads(payload)
            if fields['epoch'] > after:
                changes[fields['epoch']] = dict(entry=entry, seq=seq, epoch=fields['epoch'],
                                                agreement=fields['agreement'], boxes=fields['boxes'])
        return [changes[epoch] for epoch in sorted(changes)]

    def member_epochs(self, room: str) -> dict[str, int]:
        """The epoch of the body of the `member` entry of each member in the list."""
        return dict(self.db.execute('''SELECT m.member, e.epoch FROM team_members m
            JOIN team_entries e ON e.room=m.room AND e.id=m.entry WHERE m.room=?''', (room,)).fetchall())

    def older_entries(self, room: str, member: str, epoch: int, limit: int) -> list[dict]:
        """The kept `member`, `bot` and `page` entries of `member` with a body of an epoch before `epoch`, in the
        order of the log, at most `limit`. This Mac writes them again with the space key of `epoch`."""
        return self._rows(('id', 'payload'), f'''SELECT id, payload FROM team_entries WHERE room=? AND member=?
            AND kept=1 AND kind IN ({", ".join("?" * len(WRITTEN_AGAIN))}) AND epoch<? ORDER BY seq LIMIT ?''',
                          (room, member, *WRITTEN_AGAIN, epoch, limit))

    # The invites of this Mac

    def add_invite(self, room: str, ticket_hash: str, expires: int) -> None:
        """Keep the hash of the ticket of an invite and its end, so a removal can remove the ticket first."""
        self.db.execute('INSERT OR REPLACE INTO team_invites (room, hash, expires) VALUES (?, ?, ?)',
                        (room, ticket_hash, expires))

    def invites(self, room: str) -> list[tuple[str, int]]:
        """The kept invites of the space: the hash of each ticket and its end, oldest end first."""
        return [tuple(row) for row in self.db.execute(
            'SELECT hash, expires FROM team_invites WHERE room=? ORDER BY expires, hash', (room,))]

    def drop_invite(self, room: str, ticket_hash: str) -> None:
        self.db.execute('DELETE FROM team_invites WHERE room=? AND hash=?', (room, ticket_hash))

    def drop_old_invites(self, now: float) -> None:
        """Forget the invites whose saved end is more than MAX_TICKET_SECONDS in the past. The relay deleted their
        tickets by then, also when its count started later than the count of this Mac."""
        self.db.execute('DELETE FROM team_invites WHERE expires<=?', (int(now) - MAX_TICKET_SECONDS,))

    def _show_agent(self, space: str, entry: dict, profile: dict | None) -> None:
        """Set the row of a `bot` entry: the profile that read_entry found valid for another member, or the profile
        of an own entry as this Mac wrote it. No row when a field does not fit."""
        self.db.execute('DELETE FROM team_pages WHERE room=? AND entry=?', (space, entry['id']))
        if profile is None:
            self.db.execute('DELETE FROM team_bots WHERE room=? AND entry=?', (space, entry['id']))
            return
        self.db.execute('''INSERT INTO team_bots (room, entry, member, name, avatar, color, open, direct)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (room, entry) DO UPDATE SET member=excluded.member,
            name=excluded.name, avatar=excluded.avatar, color=excluded.color, open=excluded.open,
            direct=excluded.direct''',
                        (space, entry['id'], entry['member'], profile['name'], profile['avatar'], profile['color'],
                         int(profile.get('open') is True), int(profile.get('direct') is True)))
        self._name(space, entry['id'], entry['member'], 'bot', profile['name'])

    def _name(self, space: str, entry: str, member: str, kind: str, name: str) -> None:
        """Keep the name that the store shows for a member or an agent. No `delete` entry removes it (see team_names).

        The upsert changes a row only when a value is new, so its row count tells whether the row is new or changed.
        A same name changes nothing and adds no event.
        """
        if self.db.execute('''INSERT INTO team_names (room, entry, member, kind, name) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (room, entry) DO UPDATE SET member=excluded.member, kind=excluded.kind, name=excluded.name
            WHERE team_names.member!=excluded.member OR team_names.kind!=excluded.kind
                OR team_names.name!=excluded.name''', (space, entry, member, kind, name)).rowcount:
            self._names_changed(space, member if kind == 'member' else None)
            if kind == 'bot':
                # The name of an agent decides whether a phone of a member lists it (team_phones._phone_names), and the
                # Space screen shows it, so a new or changed name is a change of the space (TEAM_EVENT).
                self.changed.add(space)
            # A chat with an agent shows its messages once the `bot` entry comes, and it names the agent.
            if kind == 'bot' and self.db.execute('SELECT 1 FROM team_directs WHERE room=? AND bot=? LIMIT 1',
                                                 (space, entry)).fetchone():
                self.bot_directed.add((space, entry))

    def _names_changed(self, space: str, member: str | None = None) -> None:
        """A direct chat names its other member, so a new name of `member` changes that chat."""
        if member and self.db.execute('SELECT 1 FROM team_directs WHERE room=? AND member=? AND bot IS NULL LIMIT 1',
                                      (space, member)).fetchone():
            self.directed.add((space, member))

    def _relay_time(self, space: str, existing: dict, at: int) -> None:
        """Take the time of the relay for a write that the store has with another time.

        This Mac stores its own write at once, with the clock of this Mac, because the answer of a write has no time.
        The read of the same write gives the time of the relay. Each Mac shows the time of the relay in the chat, so
        the clock of one Mac does not change what the others see.
        """
        self.db.execute('UPDATE team_entries SET at=? WHERE room=? AND id=?', (at, space, existing['id']))
        old, new = relay_time(existing['at']), relay_time(at)
        if existing['kind'] != 'direct' or new is None:
            return
        if not self.db.execute('''UPDATE team_directs SET created_at=CASE WHEN created_at=? THEN ? ELSE created_at END,
                updated_at=? WHERE room=? AND entry=? AND updated_at=?''',
                               (old, new, new, space, existing['id'], old)).rowcount:
            return
        chat = self.db.execute('SELECT member, bot FROM team_directs WHERE room=? AND entry=?',
                               (space, existing['id'])).fetchone()
        self._direct_changed(space, {tuple(chat)})

    def _show_direct(self, space: str, entry: dict, rev: int, direct: dict | None) -> set[tuple[str, str | None]]:
        """Set the row of a `direct` entry, or remove it. `direct` is what the box gave this Mac: the other member of
        the chat, the text, the reply, the agent and the page. It is None for a box that does not open for this Mac or
        does not fit, and for a `delete` entry over a direct message. Return the chats that changed, each as the other
        member and the agent (None for a chat of two people).

        The times follow the rule of a message: `created_at` is the `at` of the first write that this Mac saw, and
        `updated_at` the `at` of this write. A message is edited when its `rev` is over 1.
        """
        before = self.db.execute('SELECT member, bot FROM team_directs WHERE room=? AND entry=?',
                                 (space, entry['id'])).fetchone()
        changed = {tuple(before)} if before else set()
        # A row of a phone member is never an entry of the log: an entry of the log with its ID changes nothing.
        if before and self.phones and self.db.execute('SELECT 1 FROM team_phones WHERE member=?',
                                                      (before[0],)).fetchone():
            return set()
        at = relay_time(entry['at'])
        if direct is None or at is None:
            self.db.execute('DELETE FROM team_directs WHERE room=? AND entry=?', (space, entry['id']))
            return changed
        agent, page, ask, thread = direct.get('bot'), direct.get('page'), direct.get('ask'), direct.get('thread')
        self.db.execute('''INSERT INTO team_directs (room, entry, first, writer, member, text, reply_to, created_at,
            updated_at, edited, bot, page, preview, ask, thread, answer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (room, entry) DO UPDATE SET first=excluded.first, writer=excluded.writer, member=excluded.member, text=excluded.text,
            reply_to=excluded.reply_to, updated_at=excluded.updated_at, edited=excluded.edited, bot=excluded.bot,
            page=excluded.page, preview=excluded.preview, ask=excluded.ask, thread=excluded.thread, answer=excluded.answer''',
                        (space, entry['id'], entry['first'], entry['member'], direct['member'], direct['text'],
                         direct['reply_to'], at, at, int(rev > 1), agent, page, stored_preview(direct.get('preview')),
                         json.dumps(ask) if ask else None, thread, direct.get('answer')))
        # Only the person starts a conversation: its ID is the entry ID of its first message, and each message of the
        # person in it names it. Each message of the person counts, so a removal or a late read of the first message
        # loses nothing. The person is this Mac on a person's Mac, and the other member on a Mac for a team only. A
        # message of the agent only joins a conversation of the person (THREAD_OF).
        own = entry['member'] == self.db.execute('SELECT member FROM team_rooms WHERE room=?', (space,)).fetchone()[0]
        if agent is not None and thread is not None and own != self.answers:
            self.db.execute('INSERT OR IGNORE INTO team_direct_threads (room, member, bot, thread) VALUES (?, ?, ?, ?)',
                            (space, direct['member'], agent, thread))
        return changed | {(direct['member'], agent)}

    def _direct_changed(self, space: str, chats) -> None:
        """Note the direct chats that changed, each as the other member and the agent (None for a chat of two people),
        for the event of each kind of chat (TeamSync._team_tell)."""
        for member, agent in chats:
            if agent is None:
                self.directed.add((space, member))
            else:
                self.bot_directed.add((space, agent))

    def _show_reaction(self, space: str, entry: dict, reaction: dict | None) -> None:
        """Set the row of an entry that says a reaction, or delete it (docs/team-log.md, "Reactions"). `reaction` is
        what the newest write of the entry says: the message, the emoji, and `peer` and `bot` of a reaction in a direct
        chat. It is None for a write that does not fit, a box that does not open for this Mac, and a write of another
        kind over the entry: then the entry says no reaction, and its row goes.

        Each row holds the newest write of one entry, and an empty emoji keeps its row with its `seq`. A view takes the
        row with the highest `seq` for each message, member and chat (SHOWN_REACTIONS). So the state depends only on the
        newest write of each entry, and each Mac shows the same reactions in whatever order it applies the entries.

        A write changes at most the shown reaction of its own member, at the old place of the entry (its message and
        chat before) and at its new place. So the store compares only that one reaction, before and after, with one
        index search each (own_reaction), and the chat of a message gets its event only when it changes.
        """
        member = entry['member']
        old = self.db.execute('SELECT message, peer, bot FROM team_reactions WHERE room=? AND entry=?',
                              (space, entry['id'])).fetchone()
        chats = {tuple(old)} if old else set()
        if reaction is not None:
            chats.add((reaction['message'], reaction['peer'], reaction['bot']))
        before = {chat: self.own_reaction(space, chat[0], member, chat[1], chat[2]) for chat in chats}
        if reaction is None:
            self.db.execute('DELETE FROM team_reactions WHERE room=? AND entry=?', (space, entry['id']))
        else:
            self.db.execute('''INSERT INTO team_reactions (room, entry, message, member, emoji, seq, peer, bot)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (room, entry) DO UPDATE SET message=excluded.message,
                member=excluded.member, emoji=excluded.emoji, seq=excluded.seq, peer=excluded.peer, bot=excluded.bot
                WHERE excluded.seq >= team_reactions.seq''',
                            (space, entry['id'], reaction['message'], entry['member'], reaction['emoji'], entry['seq'],
                             reaction['peer'], reaction['bot']))
        for chat, shown in before.items():
            if self.own_reaction(space, chat[0], member, chat[1], chat[2]) != shown:
                self._reaction_changed(space, *chat)

    def _reaction_changed(self, space: str, message: str, peer: str | None, agent: str | None) -> None:
        """Note the chat whose message shows other reactions now, for the event of a change of its messages. A reaction
        on a message that the store does not have changes no chat."""
        if peer is not None and self.db.execute('SELECT 1 FROM team_directs WHERE room=? AND entry=? AND member=? AND bot IS ?',
                             (space, message, peer, agent)).fetchone():
            self._direct_changed(space, {(peer, agent)})

    def own_reaction(self, room: str, message: str, member: str, peer: str | None = None,
                     bot: str | None = None) -> str:
        """The emoji that the reaction of `member` on a message of a chat shows (`peer` and `bot` as in reactions_of),
        or an empty text: the emoji of the row of the member with the highest `seq` there (OWN_REACTION)."""
        row = self.db.execute(OWN_REACTION, (room, message, peer, bot, member)).fetchone()
        return row[0] if row else ''

    def reactions_of(self, room: str, entries, peer: str | None = None,
                     bot: str | None = None) -> dict[str, list[tuple[str, str]]]:
        """The reactions that show on these direct messages, by entry ID: (emoji, member) in the order of the log. A
        message takes only the reactions in the boxes of its chat: the other member `peer`, and `bot` for a chat with a
        agent. So a reaction never shows in another chat than the one that it names. One query reads the reactions of a
        whole page (SHOWN_REACTIONS)."""
        result: dict[str, list[tuple[str, str]]] = {}
        for message, emoji, member in self.db.execute(SHOWN_REACTIONS, (room, json.dumps(sorted(set(entries))), peer,
                                                                         bot)):
            result.setdefault(message, []).append((emoji, member))
        return result

    def _show_page(self, space: str, entry: dict, fields: dict, page: dict | None, other: bool) -> None:
        """Set the row of a `page` entry. `page` is what read_entry found valid, or None.

        A page that breaks a rule keeps a row that is not valid, so the pin of this Mac and the time of the first
        write stay. The relay gives the times: `updated_at` is the `at` of this write. The row of an own page keeps
        the agent and the version that this Mac wrote, also when the page is not valid, so that the publish step does
        not write it again in each pass.
        """
        at = relay_time(entry['at'])
        if page is None or at is None:
            page = dict.fromkeys(('bot', 'key', 'title', 'format', 'summary', 'size', 'expires_at'))
        valid = page['bot'] is not None
        agent, version = (page['bot'], None) if other else (fields.get('bot'), fields.get('version'))
        # This Mac wrote the own payload, but its row keeps only values that SQLite stores as they are.
        agent = agent if isinstance(agent, str) and HEX32.fullmatch(agent) else None
        version = version if number(version) else None
        self.db.execute('DELETE FROM team_bots WHERE room=? AND entry=?', (space, entry['id']))
        self.db.execute('''INSERT INTO team_pages (room, entry, member, valid, bot, version, key, title, format,
            summary, size, rev, expires_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (room, entry) DO UPDATE SET member=excluded.member, valid=excluded.valid, bot=excluded.bot,
            version=excluded.version, key=excluded.key, title=excluded.title, format=excluded.format,
            summary=excluded.summary, size=excluded.size, rev=excluded.rev, expires_at=excluded.expires_at,
            updated_at=excluded.updated_at, created_at=COALESCE(team_pages.created_at, excluded.created_at)''',
                        (space, entry['id'], entry['member'], int(valid), agent, version, page['key'], page['title'],
                         page['format'], page['summary'], page['size'], fields['rev'], page['expires_at'], at, at))

    def _note_direct_fresh(self, space: dict, entry: dict) -> None:
        """Note a direct message of another member that can notify the phone of the person (docs/team-log.md,
        "Notifications of a direct message").

        The caller checked that this is the first write of a direct message of another member that this Mac sees, and
        that its box opened for this Mac. The message also shows now, is under TRIGGER_SECONDS old, and is after the
        read position of its chat.
        """
        if self.clock() * 1000 - entry['at'] >= TRIGGER_SECONDS * 1000:
            return
        row = self.direct(space['room'], entry['id'])
        if row is None or entry['first'] <= self.direct_read_position(space['room'], row['member'], row['bot'],
                                                                      thread_key(row)):
            return
        self.fresh_directs.setdefault(space['room'], []).append(entry['id'])

    def _note_notice_fresh(self, space: dict, entry: dict) -> None:
        """Note a new notice of another member that can notify the phone of the person. Like a message, it is under
        TRIGGER_SECONDS old, and the space has a read position, so the board that a Mac reads after a join notifies
        nothing."""
        if self.clock() * 1000 - entry['at'] >= TRIGGER_SECONDS * 1000:
            return
        if self.db.execute('SELECT 1 FROM team_reads WHERE room=?', (space['room'],)).fetchone() is None:
            return
        self.fresh_notices.setdefault(space['room'], []).append(entry['id'])

    def notice(self, room: str, entry: str) -> dict | None:
        """One notice of the space that fits, as `notices` gives it, with the name of its author in `member_name`
        (None when the store has no name), or None."""
        found = next((notice for notice in self.notices(room) if notice['entry'] == entry), None)
        if found is None:
            return None
        row = self.db.execute("SELECT name FROM team_names WHERE room=? AND member=? AND kind='member'",
                              (room, found['member'])).fetchone()
        return dict(found, member_name=row[0] if row else None)

    # The triggers of the agents of this Mac

    def _queue_direct_trigger(self, space: dict, entry: dict, direct: dict) -> None:
        """Queue a turn for the agent of this Mac that a direct message names (docs/team-log.md, "The Mac with no
        person", rule 3). The box opened for this Mac, so `to` names it. The message is under TRIGGER_SECONDS old, its
        member is in the member list, and its `bot` is the `bot` entry of an agent of this Mac that answers in the space.
        A direct message names an agent by its `bot` entry only."""
        room_id = space['room']
        if direct['bot'] is None or self.clock() * 1000 - entry['at'] >= TRIGGER_SECONDS * 1000:
            return
        if self.member(room_id, entry['member']) is None:
            return
        for agent, share in self.answering(room_id):
            if share == direct['bot']:
                self._queue(room_id, agent, entry['id'])
                if direct.get('by') == 'coconut':
                    self.db.execute('INSERT OR IGNORE INTO team_marks (mark) VALUES (?)',
                                    (f'{SEAT_MARK}{room_id}:{entry["id"]}',))

    def _queue(self, room_id: str, agent: str, entry: str) -> None:
        """Add a trigger of an agent. The direct chats share the bound of MAX_WAITING triggers that wait for one agent in
        one space. Over it, the agent skips the message, with a log line and no text."""
        if self.full(room_id, agent):
            log.warning('coconut.team_log room %s: the bot %s has %d messages that wait, so it skips the entry %s.',
                        room_id[:8], agent, MAX_WAITING, entry)
            return
        if self.db.execute('INSERT OR IGNORE INTO team_triggers (room, bot, entry) VALUES (?, ?, ?)',
                           (room_id, agent, entry)).rowcount:
            self.triggered.add(room_id)

    def full(self, room_id: str, bot: str) -> bool:
        """The agent has MAX_WAITING triggers that wait in the space, so _queue skips a new message."""
        return self.db.execute('SELECT COUNT(*) FROM team_triggers WHERE room=? AND bot=? AND started=0',
                               (room_id, bot)).fetchone()[0] >= MAX_WAITING

    def answering(self, room: str) -> list[tuple[str, str]]:
        """The agents of this Mac that answer in the chat of the space, each with the entry ID of its `bot` entry: shared
        with the space, not archived, and with their chat connected. The `bots` table holds the records."""
        return self.db.execute('''SELECT s.bot, s.entry FROM team_shares s JOIN bots b ON b.id=s.bot
            WHERE s.room=? AND json_extract(b.data, '$.chat')=1 AND COALESCE(json_extract(b.data, '$.archived'), 0)=0
            ORDER BY s.bot''', (room,)).fetchall()

    @property
    def trigger_chat(self) -> str:
        """The SQL of the chat of a trigger `t`: TRIGGER_CHAT, or GROUP_TRIGGER_CHAT while the store has the tables of
        the group chats (`groups`)."""
        return GROUP_TRIGGER_CHAT if self.groups else TRIGGER_CHAT

    def next_trigger(self, room: str, bot: str, chat: str) -> dict | None:
        """The oldest trigger of the agent in the space and in the chat `chat` (TRIGGER_CHAT) whose turn did not begin."""
        rows = self._rows(TRIGGER_FIELDS, f'''SELECT {", ".join(TRIGGER_FIELDS)} FROM team_triggers t
            WHERE room=? AND bot=? AND started=0 AND {self.trigger_chat}=? ORDER BY number LIMIT 1''', (room, bot, chat))
        return rows[0] if rows else None

    def waiting(self) -> list[tuple[str, str, str]]:
        """Each space, agent and chat (TRIGGER_CHAT) with a trigger whose turn did not begin, in the order of their oldest
        trigger."""
        return [tuple(row) for row in self.db.execute(f'''SELECT room, bot, {self.trigger_chat} AS chat FROM team_triggers t
            WHERE started=0 GROUP BY room, bot, chat ORDER BY MIN(number)''')]

    def started_triggers(self) -> list[dict]:
        """The triggers whose turn began and did not end: the service stopped in their turn."""
        return self._rows(TRIGGER_FIELDS, f'SELECT {", ".join(TRIGGER_FIELDS)} FROM team_triggers WHERE started=1 '
                                          'ORDER BY number')

    def start_trigger(self, number: int) -> None:
        self.db.execute('UPDATE team_triggers SET started=1, runs=runs+1 WHERE number=?', (number,))

    def again_trigger(self, number: int) -> None:
        """Queue a started trigger again in its place: a restart stopped its run (TeamTurns._turns_recover, _turns_run_one)."""
        self.db.execute('UPDATE team_triggers SET started=0 WHERE number=?', (number,))

    def drop_trigger(self, number: int) -> None:
        """Delete a trigger, and the seat marks of the triggers that are gone, whichever way they went."""
        self.db.execute('DELETE FROM team_triggers WHERE number=?', (number,))
        self.db.execute("DELETE FROM team_marks WHERE substr(mark, 1, 5)=? AND substr(mark, 6) NOT IN "
                        "(SELECT room || ':' || entry FROM team_triggers)", (SEAT_MARK,))

    def seated(self, room: str, entry: str) -> bool:
        """True for a direct message that Coconut wrote in its person's seat (SEAT_MARK)."""
        mark = f'{SEAT_MARK}{room}:{entry}'
        return self.db.execute('SELECT 1 FROM team_marks WHERE mark=?', (mark,)).fetchone() is not None

    # The direct chats of the agents of this Mac. The member of such a chat is the person, and its `bot` is a
    # `bot` entry of this Mac, so SHOWN_DIRECT does not hold here: OWN_BOT_DIRECT does.

    def bot_direct(self, room: str, entry: str) -> dict | None:
        """One message of a direct chat of a person with an agent of this Mac, or None."""
        rows = self._rows(DIRECT_FIELDS, self._direct_sql('d.entry=?', OWN_BOT_DIRECT), (room, entry))
        return rows[0] if rows else None

    def bot_context(self, room: str, member: str, bot: str, first: int, limit: int, thread: str | None = None
                    ) -> list[dict]:
        """The messages of one conversation (`thread`, None for the original one) of the direct chat of `member` with a
        agent of this Mac (its `bot` entry ID) before `first` and after the newest message of the agent there, at most
        `limit`, oldest first."""
        last = self.db.execute(f'''SELECT MAX(d.first) FROM team_directs d JOIN team_rooms r ON r.room=d.room
            WHERE d.room=? AND d.member=? AND d.bot=? AND d.writer=r.member AND {THREAD_OF} IS ?''',
                               (room, member, bot, thread)).fetchone()[0]
        rows = self._rows(DIRECT_FIELDS, self._direct_sql(
            f'd.member=? AND d.bot=? AND {THREAD_OF} IS ? AND d.first<? AND d.first>? ORDER BY d.first DESC LIMIT ?',
            OWN_BOT_DIRECT), (room, member, bot, thread, first, last or 0, limit))
        return rows[::-1]

    # What this Mac shares

    def shares(self, room: str) -> dict[str, str]:
        """The agents of this Mac that author a page in the space, each with the entry ID of its `bot` entry."""
        return dict(self.db.execute('SELECT bot, entry FROM team_shares WHERE room=? ORDER BY bot', (room,)).fetchall())

    def shared(self, bot: str) -> bool:
        return self.db.execute('SELECT 1 FROM team_shares WHERE bot=? LIMIT 1', (bot,)).fetchone() is not None

    def layout_owned_elsewhere(self, room: str, bot: str) -> bool:
        """A space keeps its layout when its agent joins or leaves another space."""
        return self.db.execute('SELECT 1 FROM team_rooms WHERE layout_agent=? AND room<>? LIMIT 1',
                               (bot, room)).fetchone() is not None

    def rooms_of(self, bot: str) -> list[str]:
        """The spaces that this Mac shares the agent with."""
        return [row[0] for row in self.db.execute('SELECT room FROM team_shares WHERE bot=? ORDER BY room', (bot,))]

    def share(self, room: str, bot: str, entry: str) -> bool:
        """Share an agent with the space. An agent that the space has keeps its entry ID. True when the agent is new there."""
        return self.db.execute('INSERT OR IGNORE INTO team_shares (room, bot, entry) VALUES (?, ?, ?)',
                               (room, bot, entry)).rowcount > 0

    def unshare(self, room: str, bot: str) -> bool:
        """Stop sharing an agent with the space. True when the space had the agent."""
        return self.db.execute('DELETE FROM team_shares WHERE room=? AND bot=?', (room, bot)).rowcount > 0

    def page_entries(self, room: str) -> dict[str, str]:
        """The entry ID of each page of this Mac that the space has or had as a `page` entry."""
        return dict(self.db.execute('SELECT document, entry FROM team_page_entries WHERE room=?', (room,)).fetchall())

    def add_page_entry(self, room: str, page: str, entry: str) -> None:
        self.db.execute('INSERT INTO team_page_entries (room, document, entry) VALUES (?, ?, ?)', (room, page, entry))

    def drop_page_entry(self, room: str, page: str) -> None:
        self.db.execute('DELETE FROM team_page_entries WHERE room=? AND document=?', (room, page))

    def written(self, room: str, member: str) -> dict[str, tuple]:
        """The `bot` and `page` entries that this Mac wrote and did not delete, each with its form: the profile and
        the marks `open` and `direct` of an agent, or the agent and the version of a page. `accept` keeps the form in
        columns, so no payload is parsed."""
        agents = self.db.execute('SELECT entry, name, avatar, color, open, direct FROM team_bots WHERE room=? AND member=?',
                               (room, member)).fetchall()
        pages = self.db.execute('SELECT entry, bot, version FROM team_pages WHERE room=? AND member=?',
                                (room, member)).fetchall()
        return {entry: ('bot', *form) for entry, *form in agents} | {entry: ('page', *form) for entry, *form in pages}

    def shows(self, room: str) -> bool:
        """True when the Library shows something of the space now: an agent of another member."""
        return self.db.execute('''SELECT 1 FROM team_bots b JOIN team_rooms r ON r.room=b.room
            WHERE b.room=? AND b.member!=r.member LIMIT 1''', (room,)).fetchone() is not None

    def bots(self, room: str) -> list[dict]:
        """The valid `bot` entries of the other members of the space, for the Space screen."""
        return self._rows(TEAM_BOT, '''SELECT b.entry, b.member, b.name, b.avatar, b.color, b.open, b.direct
            FROM team_bots b
            JOIN team_rooms r ON r.room=b.room WHERE b.room=? AND b.member!=r.member ORDER BY b.name, b.entry''',
                          (room,))

    # Direct messages

    def direct_waits(self, room: str) -> list[dict]:
        """The waiting `direct` entries of the space, as rows of `team_entries`, in the order of the log."""
        return self._rows(ENTRY_FIELDS, f'''SELECT {", ".join("e." + name for name in ENTRY_FIELDS)} FROM team_entries e
            JOIN team_direct_waits w ON w.room=e.room AND w.entry=e.id WHERE e.room=? ORDER BY e.seq''', (room,))

    def end_wait(self, room: str, entry: dict, direct: dict | None) -> None:
        """End the wait of a `direct` entry after its last try. `direct` is what its box gave this Mac: a message or
        None. A message that shows now is history: it changes its chat and notifies
        nothing. A newer write of the entry since the try has its own wait, so this one changes nothing then."""
        current = self.entry(room, entry['id'])
        if current is None or current['seq'] != entry['seq']:
            return
        if not self.db.execute('DELETE FROM team_direct_waits WHERE room=? AND entry=?', (room, entry['id'])).rowcount:
            return
        self._direct_changed(room, self._show_direct(room, entry, entry['rev'], direct))

    def direct(self, room: str, entry: str) -> dict | None:
        """One direct message that this Mac shows, or None."""
        rows = self._rows(DIRECT_FIELDS, self._direct_sql('d.entry=?'), (room, entry))
        return rows[0] if rows else None

    # A direct chat is the other member and the agent: None for a chat of two people, or the entry ID of the `bot` entry
    # of a chat with an agent. Each query reads only the messages of its own chat (`d.bot IS ?`), and a message with `bot`
    # shows only by the rule of SHOWN_DIRECT.

    def directs(self, room: str, member: str, before: int | None = None, limit: int = 50,
                bot: str | None = None, thread: str | None = None) -> list[dict]:
        """The messages of one direct chat before the `first` of `before`, newest first, at most `limit`. A page with
        `before` has `d.first<?` as a plain term, so the index team_directs_chat starts there. With `thread`, only the
        messages of one conversation: an empty text is the original one."""
        if thread is not None:
            return self._rows(DIRECT_FIELDS, self._direct_sql(
                f'''d.member=? AND d.bot IS ? AND COALESCE({THREAD_OF}, '')=? AND d.first<?
                ORDER BY d.first DESC LIMIT ?'''), (room, member, bot, thread, before or 2 ** 62, limit))
        if before is None:
            return self._rows(DIRECT_FIELDS, self._direct_sql(
                'd.member=? AND d.bot IS ? ORDER BY d.first DESC LIMIT ?'), (room, member, bot, limit))
        return self._rows(DIRECT_FIELDS, self._direct_sql(
            'd.member=? AND d.bot IS ? AND d.first<? ORDER BY d.first DESC LIMIT ?'),
                          (room, member, bot, before, limit))

    def directs_of(self, room: str, member: str, entries, bot: str | None = None) -> dict[str, dict]:
        """The messages of these entry IDs in one direct chat, by entry ID, in one query."""
        rows = self._rows(DIRECT_FIELDS, self._direct_sql(
            'd.member=? AND d.bot IS ? AND d.entry IN (SELECT value FROM json_each(?))'),
                          (room, member, bot, json.dumps(sorted(set(entries)))))
        return {row['entry']: row for row in rows}

    @staticmethod
    def _direct_sql(where: str, shown: str = SHOWN_DIRECT) -> str:
        # The name of the other member and of the agent is the last one that the store showed, also after a `delete`
        # (team_names).
        return f'''SELECT d.entry, d.first, d.writer, d.member, n.name, d.text, d.reply_to, d.created_at, d.updated_at,
            d.edited, d.bot, k.name, d.page, d.preview, {THREAD_OF}, d.ask, d.answer FROM team_directs d
            LEFT JOIN team_names n ON n.room=d.room AND n.member=d.member AND n.kind='member'
            LEFT JOIN team_names k ON k.room=d.room AND k.entry=d.bot AND k.kind='bot'
            WHERE d.room=? AND {shown} AND {where}'''

    def direct_read_position(self, room: str, member: str, bot: str | None = None, thread: str | None = None) -> int:
        """The `first` of the newest message that the person read in one direct chat. It starts at 0, so each message
        that arrives counts as unread. A chat with an agent keeps its position in team_bot_direct_reads. With `thread`
        (an empty text for the original conversation), the position of that conversation of a chat with an agent: the
        higher of the position of the chat and its own."""
        if bot is not None and thread is not None:
            row = self.db.execute('SELECT read FROM team_direct_threads WHERE room=? AND member=? AND bot=? AND thread=?',
                                  (room, member, bot, thread)).fetchone()
            return max(row[0] if row else 0, self.direct_read_position(room, member, bot))
        if bot is not None:
            row = self.db.execute('SELECT first FROM team_bot_direct_reads WHERE room=? AND bot=?',
                                  (room, bot)).fetchone()
        else:
            row = self.db.execute('SELECT first FROM team_direct_reads WHERE room=? AND member=?',
                                  (room, member)).fetchone()
        return row[0] if row else 0

    # The conversations of a direct chat with an agent (docs/team-log.md, "Conversations with an agent"). `thread` is the
    # entry ID of the first message of a conversation that the person started, or an empty text for the original one.

    def direct_threads(self, room: str, member: str, bot: str) -> list[tuple[str, int | None]]:
        """The conversations of a chat with an agent, each as (thread, archive mark): the original one first, then each
        one that the person started."""
        rows = dict(self.db.execute('''SELECT thread, archived FROM team_direct_threads WHERE room=? AND member=?
            AND bot=? ORDER BY thread''', (room, member, bot)).fetchall())
        return [('', rows.pop('', None)), *rows.items()]

    # The Library of the phone

    def library(self, current: str) -> tuple[list[dict], list[dict]]:
        """The space pages that this Mac shows, without the pages past their end, and the space agents.

        A page shows only while its `bot` entry is valid and belongs to the member of the page, and while that
        member is in the member list. So a `delete` over the bot entry or over the `member` entry hides the page.
        The Library shows a space only while it is active on this Mac, and never the own entries of this Mac.
        """
        # An agent shares some pages for a screen of the app, not for the Library: an agent's copy of each support
        # conversation, of the customer satisfaction and of the to-do lists (APP_PAGES).
        hidden = ''.join(' AND substr(p.key, 1, ?) != ?' for _ in APP_PAGES)
        pages = self._pages('(p.expires_at IS NULL OR p.expires_at > ?)' + hidden,
                            (current, *(value for prefix in APP_PAGES for value in (len(prefix), prefix))))
        agents = self._rows(LIBRARY_BOT, f'''SELECT b.room, b.entry, b.name, b.avatar, b.color, r.name, b.member, m.name
            FROM team_bots b JOIN team_members m ON m.room=b.room AND m.member=b.member
            JOIN team_rooms r ON r.room=b.room WHERE b.member!=r.member AND r.state='{ACTIVE}'
            ORDER BY r.created_at, b.room, b.name, b.entry''')
        return pages, agents

    def page(self, room: str, entry: str) -> dict | None:
        """A space page that this Mac shows, also one past its end. Else None."""
        rows = self._pages('p.room=? AND p.entry=?', (room, entry))
        return rows[0] if rows else None

    def content(self, room: str, entry: str) -> str:
        """The content of a valid space page, from the payload of its entry."""
        payload = self.db.execute('SELECT payload FROM team_entries WHERE room=? AND id=?', (room, entry)).fetchone()[0]
        # Python reads the payload as page_fields did. SQLite can take another value of a key that comes twice.
        return json.loads(payload)['content']

    def pin(self, room: str, entry: str, pinned: bool) -> None:
        self.db.execute('UPDATE team_pages SET pinned=? WHERE room=? AND entry=?', (int(pinned), room, entry))

    def _pages(self, where: str, values: tuple) -> list[dict]:
        columns = ', '.join('p.' + name for name in PAGE_FIELDS)
        return self._rows(LIBRARY_PAGE, f'''SELECT p.room, p.entry, p.bot, r.name, {columns} FROM team_pages p
            JOIN team_bots b ON b.room=p.room AND b.entry=p.bot AND b.member=p.member
            JOIN team_members m ON m.room=p.room AND m.member=p.member JOIN team_rooms r ON r.room=p.room
            WHERE p.valid=1 AND p.member!=r.member AND r.state='{ACTIVE}' AND {where}''', values)
