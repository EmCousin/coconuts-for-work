"""Team spaces on this Mac: make a space, invite, join, leave and list (docs/team-log.md, "Mac").

A space is a set of Macs that share one sealed log on the relay. This module holds the steps of the contract for one
Mac. team_sync.py copies the log, team_socket.py learns of new entries through the socket of each space, team_store.py
keeps the log, team_epochs.py makes and takes a new space key after a removal, team_keys.py keeps the secrets of each
space, team_relay.py talks to the relay, and team_helper.py does the cryptography.

The routes are for the tools on this Mac (server.py). A tool calls them on the main listener with the token of
<data>/gateway/bridge.json, as scripts/team.py does. No person is at this Mac, so the token reaches each route. The
phone of a member has routes of its own (team_phones.py).

- `GET /v1/team/rooms`: the spaces with their members, their agents and their sync state, and the agents of this Mac.
- `POST /v1/team/rooms` with `{name, member_name, avatar, color, relay, local}`: make a company. `local: true` keeps it on this host.
- `PATCH /v1/team/rooms/<room>` with `{member_name, avatar, color}`: change what the space sees for this Mac.
- `POST /v1/team/rooms/<room>/invites` with `{ttl, uses}`: make an invite link. Each member of an active space can do
  this.
- `DELETE /v1/team/rooms/<room>/members/<member>`: the admin removes another member (team_remove).
- `POST /v1/team/join` with `{link, member_name, avatar, color}`: join a space.
- `DELETE /v1/team/rooms/<room>`: leave the space, and delete its copy and its keys on this Mac.
- `POST /v1/team/sync`: read each space from the relay now, and return the spaces.
- `POST /v1/team/rooms/<room>/bots` with `{bot_id}`: share an agent of this Mac with the space.
- `DELETE /v1/team/rooms/<room>/bots/<bot_id>`: stop sharing the agent with the space.

Each page of an agent goes to the spaces of the agent, so `PUT` and `DELETE /v1/team/rooms/<room>/pages/<document>`
answer 409 with NO_PAGE_SHARE. No phone of a person is paired here, so `PUT /v1/team/rooms/<room>/notifications`
answers 409. No person writes in a direct chat here, so each route under `/v1/team/rooms/<room>/directs/<team agent
ID>` answers 409 with TEAM_ONLY (team_directs.py).

A space has no chat of people: people write to people in Messages (docs/exact.md). The routes of the Team chat, of
the named chats, of their files, reactions, typing, read positions and pins, and of a direct chat of two people answer
410 with GONE_CHAT. An older app shows that sentence.

No answer has a key, a token or an invite secret. Only the invite link, which the person shares, carries a secret.

A leave of a `joining` space always removes the space from this Mac (team_leave). Each step of a removal is safe to
repeat (team_remove).
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import logging
import re
from secrets import token_bytes, token_hex
import threading
import time
import unicodedata

from . import company
from . import team_keys
from .team_helper import TeamFormatError, TeamHelper, TeamHelperError
from .team_directs import TeamDirects, member_id
from .team_epochs import TeamEpochs
from .team_keys import ROOM_ID, TeamKeysError
from .public_pages import PublicPages
from .team_pages import TeamPages
from .team_relay import HEX64, TeamRelay, TeamRelayError, relay_origin
from .team_socket import TeamSocket
from .team_store import ACTIVE, JOINING, MAX_TICKET_SECONDS, MEMBER_LIMITS, SCHEMA, TeamStore, unicode_text
from .team_sync import INACTIVE, ROOM_ERRORS, TEAM_EVENT, TeamSync, encode_payload, member_payload, room_error, utc_now
from .team_typing import TeamTyping

__all__ = ['SCHEMA', 'Team']

# The name of this Mac's member when the caller gives none.
MEMBER_NAME = 'Member'
MAX_NAME = 80
# The format characters that the name of a person can have: the zero width joiner of an emoji sequence, and
# the tag characters of a flag such as the flag of Scotland. Other format characters, for example the marks that
# change the direction of text, can hide what a name says.
EMOJI_FORMAT = re.compile('[\u200d\U000e0020-\U000e007f]')
# The limits of the relay for a ticket (docs/team-log.md, "Limits").
INVITE_SECONDS = (60, MAX_TICKET_SECONDS)
INVITE_USES = (1, 64)
DEFAULT_INVITE_SECONDS = 86400
# `POST /v1/team/sync` waits this long for the pass that it started.
SYNC_WAIT_SECONDS = 60
# The app repeats a write one time, at once, after a lost or slow answer (the Exact app). A repeat later than this
# runs again. The limit keeps the memory small when a device sends many keys (team_phones.py).
REPLY_SECONDS = 600
REPLY_LIMIT = 256
# The label of the entry ID of a `remove` entry (removal_entry).
REMOVAL_LABEL = b'coconut room remove'
# The clock of the saved answers.
clock = time.monotonic
# The answer of each route of a chat of people (_team_route).
GONE_CHAT = 'A company has no chat of people: write to people in Messages, and to an agent in its direct chat.'
# The parts of a route after `/v1/team/rooms/<room>` that served the Team chat and the named chats.
GONE_PARTS = ('messages', 'threads', 'files', 'read', 'typing', 'chats', 'pin')

log = logging.getLogger(__name__)


def checked_name(value, noun: str, *, person: bool, limit: int = MAX_NAME) -> str:
    """Check a name, with one text for each problem. `noun` names the name in the text, for example "your name".

    The name of a space follows the rule of a link (docs/team-log.md, "Invite and join"). The helper counts the
    characters that a person sees, trims white space and line breaks, and refuses each control and format character
    (`validName` in tunnel/TeamLog.swift). This rule counts code points, which are never fewer, and refuses each
    category that starts with "C" and each line break, so it is never wider than the rule of the helper.

    The name of a person (`person`) goes only into a sealed `member` entry, so no rule of the helper applies. It can
    have an emoji with a joiner. It has no control character, no line break, no lone surrogate, no format character
    outside EMOJI_FORMAT, and no space at its start or end. A name with a character that this Python does not know
    yet, for example a new emoji, is valid. The name of a chat follows the rule of a person, with its own `limit`.
    """
    from .service_base import ServiceError
    if not isinstance(value, str) or not value:
        raise ServiceError(400, f'Give {noun}.')
    if len(value) > limit:
        raise ServiceError(400, f'Use at most {limit} characters for {noun}.')
    if not unicode_text(value):
        raise ServiceError(400, f'Use only valid text for {noun}.')
    for character in value:
        category = unicodedata.category(character)
        if category in ('Zl', 'Zp') or character in '\n\r\x0b\x0c\x1c\x1d\x1e\x85':
            raise ServiceError(400, f'Put {noun} on one line.')
        if category == 'Cc' or (category.startswith('C') and not person) or (
                category == 'Cf' and not EMOJI_FORMAT.fullmatch(character)):
            raise ServiceError(400, f'Remove the hidden characters from {noun}.')
    if value != value.strip():
        raise ServiceError(400, f'Remove the space at the start or end of {noun}.')
    return value


def member_profile(data: dict, current: dict | None = None, *, field: str = 'member_name',
                   noun: str = 'your name') -> dict:
    """What this Mac writes about itself in its `member` entry: name, avatar and color. `current` is the profile of
    the space for a change: a field that the caller leaves out keeps its value.

    An agent of this Mac (service.py) has the same three fields with the same rules: `field` names the name
    in the data, and `noun` names it in the text of an error."""
    from .service_base import ServiceError
    current = current or {'name': MEMBER_NAME, 'avatar': '', 'color': ''}
    profile = {'name': checked_name(data.get(field, current['name']), noun, person=True)}
    for field in ('avatar', 'color'):
        value = data.get(field, current[field])
        if not unicode_text(value) or len(value) > MEMBER_LIMITS[field]:
            raise ServiceError(400, f'Use text of at most {MEMBER_LIMITS[field]} characters for the {field}.')
        profile[field] = value
    return profile


def removal_entry(token: str, room: str, member: str) -> str:
    """The entry ID of the `remove` entry of a member: from the space and the member ID, so a repeat of a removal
    writes the same entry.

    The member token of the admin is the key of the HMAC. Without a secret, each member could compute the ID and write
    an entry that is not kept with it first. The relay keeps such an entry after a removal, and it gives an entry ID
    to one member only, so the admin could then never write the `remove` entry.
    """
    message = REMOVAL_LABEL + bytes.fromhex(room) + bytes.fromhex(member)
    return hmac.new(token.encode(), message, hashlib.sha256).hexdigest()[:32]


def whole(data: dict, field: str, default: int, limits: tuple[int, int], text: str) -> int:
    from .service_base import ServiceError
    value = data.get(field, default)
    if type(value) is not int or not limits[0] <= value <= limits[1]:
        raise ServiceError(400, text)
    return value


@contextlib.contextmanager
def team_errors():
    """Give the caller of a route a failure of the helper, the key file or the relay, as a text for a person."""
    from .service_base import ServiceError
    try:
        yield
    except ROOM_ERRORS as error:
        if isinstance(error, TeamHelperError):
            status = 503
        elif isinstance(error, TeamFormatError):
            status = 500
        elif isinstance(error, TeamKeysError):
            status = 409
        elif error.temporary:
            status = 503
        else:
            status = 409 if error.status in (401, 404) else 502
        raise ServiceError(status, room_error(error)) from None


class Team(TeamSync, TeamSocket, TeamPages, PublicPages, TeamDirects, TeamEpochs, TeamTyping):
    """The spaces of this Mac: the routes of the tools, and the thread that copies each log."""

    def _init_team(self):
        self.team_store = TeamStore(self.db)
        self.team_store.migrate()
        self.team_relay = TeamRelay()
        self.team_helper = TeamHelper(self.root)
        # One space operation runs at a time. It calls the relay and the helper, so it does not hold the service lock.
        self._team_operation = threading.Lock()
        # The answers of the writes of the phones, for a repeat with the same key (team_phones.py). They stay in memory
        # only. The Mac holds this lock only for a change of the dict, and takes no other lock while it holds it.
        self._team_replies = {}
        self._team_replies_lock = threading.Lock()
        self._init_team_sync()
        self._init_team_socket()
        self._init_team_pages()
        self._init_public_pages()
        self._init_team_epochs()

    def _start_team(self):
        self._team_tell_corrected()
        self._start_team_sync()
        self._start_team_socket()

    def _team_tell_corrected(self):
        """The open of the store can correct the rows of a space (TeamStore._read_marks_again). An app that is open
        gets one event for each such space and reads the space again. The store keeps each such space until this step
        (TeamStore.corrected_rooms), because the push code does not exist yet when the store opens. A stop before
        this step sends the event at the next start.

        The step must not stop or slow a start: it takes the write lock only when a space waits, and it waits at most
        MARK_WAIT_MS for it. Each error leaves the marks for the next start, with one log line. An app that connects
        reads the spaces anyway, so a late event only delays an open app."""
        if not self.team_store.corrected_waiting():
            return
        try:
            with self.team_store.short_wait(), self.transaction():
                for space in self.team_store.corrected_rooms():
                    self._team_tell(space)
        except Exception as error:
            log.warning('coconut.team_log: the start did not tell the phone of the corrected rooms (%s). The next start '
                        'tries again.', type(error).__name__)

    def _close_team(self):
        self._close_team_socket()
        self._close_team_sync()

    def team_request(self, method: str, path: str, data: dict) -> dict:
        """One of the routes at the top of this module, for a tool of this Mac. server.py checked the token of the
        bridge. A tool sends no `Idempotency-Key`, so each request runs."""
        return self._team_route(method, path, data)

    def team_drop_old_replies(self) -> None:
        """Drop the saved answers past their time. The sync thread calls this on each pass, also on a Mac without a
        space, so an answer with an invite link goes when no other write comes."""
        with self._team_replies_lock:
            self._team_prune_replies()

    def _team_prune_replies(self) -> None:
        """Drop the answers older than REPLY_SECONDS, then the oldest answers over REPLY_LIMIT. A request that runs
        keeps its slot. The caller holds the lock of the replies."""
        done = sorted((reply['at'], slot) for slot, reply in self._team_replies.items() if reply.get('stored'))
        old = clock() - REPLY_SECONDS
        over = len(done) - REPLY_LIMIT
        for number, (at, slot) in enumerate(done):
            if at < old or number < over:
                del self._team_replies[slot]

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        """Serve one route."""
        from .service_base import ServiceError
        from .team_directs import TEAM_ONLY
        from .team_pages import NO_PAGE_SHARE
        parts = path.strip('/').split('/')[2:]
        if parts == ['rooms'] and method == 'GET':
            return self.team_rooms()
        if len(parts) >= 3 and parts[0] == 'rooms' and (
                parts[2] in GONE_PARTS or parts[2] == 'directs' and len(parts) >= 4 and member_id(parts[3])):
            raise ServiceError(410, GONE_CHAT)
        if len(parts) >= 5 and parts[0] == 'rooms' and parts[2] == 'directs':
            raise ServiceError(409, TEAM_ONLY)
        if parts == ['rooms'] and method == 'POST':
            return self.team_create(data)
        if parts == ['join'] and method == 'POST':
            return self.team_join(data)
        if parts == ['sync'] and method == 'POST':
            return self.team_sync_now()
        if len(parts) == 2 and parts[0] == 'rooms' and method == 'DELETE':
            return self.team_leave(parts[1])
        if len(parts) == 2 and parts[0] == 'rooms' and method == 'PATCH':
            return self.team_profile(parts[1], data)
        if len(parts) == 3 and parts[0] == 'rooms' and parts[2] == 'invites' and method == 'POST':
            return self.team_invite(parts[1], data)
        if len(parts) == 4 and parts[0] == 'rooms' and parts[2] == 'members' and method == 'DELETE':
            return self.team_remove(parts[1], parts[3])
        if len(parts) == 4 and parts[0] == 'rooms' and parts[2] == 'pages' and method in ('PUT', 'DELETE'):
            raise ServiceError(409, NO_PAGE_SHARE)
        if len(parts) == 3 and parts[0] == 'rooms' and parts[2] == 'bots' and method == 'POST':
            return self.team_share(parts[1], data)
        if len(parts) == 4 and parts[0] == 'rooms' and parts[2] == 'bots' and method == 'DELETE':
            return self.team_unshare(parts[1], parts[3])
        if len(parts) == 3 and parts[0] == 'rooms' and parts[2] == 'notifications' and method == 'PUT':
            raise ServiceError(409, 'This Mac has no phone to notify.')
        raise ServiceError(404, 'This route was not found.')

    # Reads

    def team_rooms(self) -> dict:
        """The spaces, `helper`, and `mac_bots`: the agents of this Mac that a space can take, so a tool can find an agent by
        its name (`coconuts agent add`). An archived or deleted agent is not in that list."""
        with self.lock:
            spaces = [self._team_view(space) for space in self.team_store.rooms()]
            agents = sorted(({'id': bot['id'], 'name': bot['name']} for bot in self._all('bots')
                           if not bot.get('archived') and not bot.get('_deleted') and not bot.get('chat_of')),
                          key=lambda bot: (bot['name'].casefold(), bot['id']))
        return {'rooms': spaces, 'helper': self.team_helper.available, 'mac_bots': agents}

    def _team_view(self, space: dict) -> dict:
        """What a tool reads about a space, with no key. The caller holds the service lock."""
        entries, waiting = self.team_store.counts(space['room'])
        status = self._team_status.get(space['room'], {})
        refused = [{name: value for name, value in refusal.items() if name != 'form'}
                   for refusal in self._team_refusals.get(space['room'], {}).values()]
        is_admin = space['member'] == space['admin']
        # The admin of an active space can remove each other member (team_remove). An app reads only this field, so an
        # older service shows no action.
        removes = is_admin and space['state'] == ACTIVE
        members = [dict(member=member['member'], name=member['name'], avatar=member['avatar'], color=member['color'],
                        admin=member['member'] == space['admin'], this_mac=member['member'] == space['member'],
                        bot_only=bool(member['bot_only']), can_remove=removes and member['member'] != space['member'])
                   for member in self.team_store.members(space['room'])]
        view = {'room': space['room'], 'name': space['name'], 'relay': space['relay'], 'state': space['state'],
                'member': space['member'], 'admin': space['admin'], 'is_admin': is_admin,
                # Each member of an active space invites (team_invite). The app shows Invite only with this field.
                'can_invite': space['state'] == ACTIVE and bool(space['relay']), 'epoch': space['epoch'],
                'local': not space['relay'],
                # A space has no chat of people, so no message to delete. An older app reads the field.
                'can_delete_messages': False,
                'created_at': space['created_at'], 'members': members,
                'bots': self._team_agents(space, members),
                # A space has no chat of people (GONE_CHAT). An older app reads these fields, and shows no chat.
                'chats': [], 'can_make_chats': False, 'can_manage_chats': False,
                'sync': {'seq': space['seq'], 'entries': entries, 'waiting': waiting,
                         'synced_at': status.get('synced_at'), 'error': status.get('error'), 'refused': refused,
                         'socket': self.team_socket_open(space['room'])}}
        return view

    def _team_space(self, room_id) -> dict:
        from .service_base import ServiceError
        if not isinstance(room_id, str) or not ROOM_ID.fullmatch(room_id):
            raise ServiceError(404, 'This Mac is not in this company.')
        with self.lock:
            space = self.team_store.room(room_id)
        if space is None:
            raise ServiceError(404, 'This Mac is not in this company.')
        return space

    def _team_answer(self, room_id: str) -> dict:
        with self.lock:
            return {'room': self._team_view(self.team_store.room(room_id))}

    # Operations

    def team_create(self, data: dict) -> dict:
        """Make a space on the relay. This Mac is its admin, and it writes its `member` entry."""
        from .service_base import ServiceError
        name = checked_name(data.get('name'), 'the name of the company', person=False)
        profile = member_profile(data)
        local = data.get('local', False)
        if type(local) is not bool or (local and 'relay' in data):
            raise ServiceError(400, 'Choose either a local company or a relay.')
        if local:
            room_id, member = token_hex(32), token_hex(32)
            # A local member has no agreement key. Keep the member payload format for the existing local views.
            profile = dict(profile, entry=token_hex(16), agreement=base64.urlsafe_b64encode(bytes(32)).decode().rstrip('='))
            with self._team_operation, self.transaction():
                self.team_store.add_room(room=room_id, relay='', name=name, member=member, admin=member,
                                         state=ACTIVE, epoch=0, profile=json.dumps(profile), created_at=utc_now(),
                                         layout_agent='')
                space = self.team_store.room(room_id)
                self._team_accept_local(space, profile['entry'], True, encode_payload(member_payload(profile), 1, utc_now()))
            self.team_wake()
            return self._team_answer(room_id)
        try:
            relay = relay_origin(data.get('relay') or company.relay_url(self.root))
        except ValueError:
            raise ServiceError(400, 'Use the HTTPS address of a Coconuts server, without a path.') from None
        with self._team_operation, team_errors():
            made = self.team_helper.member()
            room_id = token_hex(32)
            try:
                self.team_relay.create(relay, room_id, self._team_claim(room_id, made), tries=2)
            except TeamRelayError as error:
                if error.status == 429:
                    raise ServiceError(429, 'This network made too many companies. Try again in an hour.') from None
                raise
            # The space exists now. A stop before the next lines leaves a space that no Mac can use: nobody else has
            # its ID or the key of its admin, and the relay deletes it after its idle time.
            team_keys.write(self.root, room_id, member_key=made['member_key'], agreement_key=made['agreement_key'],
                            token=made['token'], keys={0: base64.b64encode(token_bytes(32)).decode()})
            with self.transaction():
                self.team_store.add_room(
                    room=room_id, relay=relay, name=name, member=made['member'], admin=made['member'], state=ACTIVE,
                    epoch=0, profile=json.dumps(dict(profile, entry=token_hex(16), agreement=made['agreement'])),
                    created_at=utc_now(), layout_agent='')
                self._event(TEAM_EVENT, {'team': room_id})
        self._team_first_write(room_id)
        return self._team_answer(room_id)

    def team_invite(self, room_id: str, data: dict) -> dict:
        """Make an invite: a ticket and a sealed welcome on the relay, and the link that the person shares.

        Each member of an active space invites, not only the admin. The welcome names the admin of the space, and the
        Mac that joins checks that name with the relay (team_join).
        """
        from .service_base import ServiceError
        space = self._team_space(room_id)
        if space['state'] != ACTIVE:
            raise ServiceError(409, INACTIVE[space['state']])
        if not space['relay']:
            raise ServiceError(409, 'A local company cannot invite another computer.')
        ttl = whole(data, 'ttl', DEFAULT_INVITE_SECONDS, INVITE_SECONDS,
                    'An invite link lasts from 1 minute to 7 days. Choose a time in that range.')
        uses = whole(data, 'uses', 1, INVITE_USES, 'An invite link admits 1 to 64 Macs. Choose a number in that range.')
        with self._team_operation, team_errors():
            secrets = team_keys.read(self.root, room_id)
            key = secrets['keys'].get(str(space['epoch']))
            if key is None:
                raise TeamKeysError('This Mac has no room key for its epoch.')
            secret = base64.b64encode(token_bytes(32)).decode()
            expires = int(time.time()) + ttl
            ticket = self.team_helper.ticket(secret)
            welcome = self.team_helper.seal_welcome(room_id, secret, space['epoch'], key, space['admin'], space['name'])
            try:
                # The link comes before the ticket, so a link that the helper refuses leaves no ticket on the relay.
                link = self.team_helper.link(room_id, secret, expires, space['relay'], space['name'])
            except TeamFormatError:
                raise ServiceError(409, 'This Mac cannot make an invite link for this company. Update Coconuts, then try '
                                        'again.') from None
            # The record comes before the ticket, because the relay can take a ticket without an answer. A removal
            # then removes a ticket that the relay does not have, and that is no error. Only the admin's Mac uses its
            # records: the relay deletes the tickets of the other members at a removal.
            with self.transaction():
                self.team_store.drop_old_invites(time.time())
                self.team_store.add_invite(room_id, ticket['hash'], expires)
            try:
                self.team_relay.add_ticket(space['relay'], room_id, secrets['token'], ticket['hash'], ttl, uses, welcome, tries=2)
            except TeamRelayError as error:
                if error.status == 409:
                    raise ServiceError(409, 'The company has 8 open invite links. Wait until one ends, then try again.') from None
                if error.status == 403:
                    # A relay from before member invites takes a ticket only from the admin.
                    raise ServiceError(403, 'The server of this company lets only the admin invite. Ask the admin for a '
                                            'link.') from None
                raise
        return {'link': link, 'expires': expires, 'uses': uses}

    def team_join(self, data: dict) -> dict:
        """Join a space with an invite link: show the ticket and the proof, open the welcome, and write the `member`
        entry of this Mac. The sync then reads the log from its start.

        The Mac saves its keys before it asks the relay. When the relay does not answer, the space stays `joining`,
        and a join with a link of the same space and relay asks again with the same member and token, as the
        contract allows.
        """
        from .service_base import ServiceError
        link = data.get('link')
        if not isinstance(link, str) or not 0 < len(link) <= 4096:
            raise ServiceError(400, 'Paste the invite link of the company.')
        profile = member_profile(data)
        with self._team_operation, team_errors():
            try:
                invite = self.team_helper.invite(link.strip())
                relay = relay_origin(invite['relay'])
            except (TeamFormatError, ValueError) as error:
                if getattr(error, 'code', '') == 'unknown_version':
                    raise ServiceError(400, 'A newer Coconuts made this invite link. Update Coconuts, then join again.') from None
                raise ServiceError(400, 'This is not the invite link of a company. Check the link, then try again.') from None
            if invite['expires'] <= time.time():
                raise ServiceError(410, 'The invite link is past its end. Ask for a new link.')
            room_id = invite['room']
            with self.lock:
                space = self.team_store.room(room_id)
            if space is not None and space['state'] != JOINING:
                raise ServiceError(409, 'This Mac is already in this team.')
            if space is None:
                made = self.team_helper.member()
                team_keys.write(self.root, room_id, member_key=made['member_key'], agreement_key=made['agreement_key'],
                                token=made['token'], keys={})
                with self.transaction():
                    self.team_store.add_room(
                        room=room_id, relay=relay, name=invite['name'], member=made['member'], admin='', state=JOINING,
                        epoch=0, profile=json.dumps(dict(profile, entry=token_hex(16), agreement=made['agreement'])),
                        created_at=utc_now())
                    self._event(TEAM_EVENT, {'team': room_id})
            elif space['relay'] != relay:
                # The relay of the earlier join can have taken the join, so the member token of this Mac is valid
                # there. The token goes to no other relay.
                raise ServiceError(409, 'This Mac already tries to join this company with a link of another server. '
                                        'Leave the company on this Mac, then join again.')
            else:
                # An earlier join got no answer. This one asks the same relay again, with the keys of that join.
                with self.transaction():
                    self.team_store.update_room(room_id, name=invite['name'])
            with self.lock:
                space = self.team_store.room(room_id)
            secrets = team_keys.read(self.root, room_id)
            claim = self._team_claim(room_id, dict(secrets, member=space['member']))
            try:
                welcome = self.team_relay.join(relay, room_id, self.team_helper.ticket(invite['secret'])['ticket'], claim, tries=2)
            except TeamRelayError as error:
                if error.temporary:
                    raise ServiceError(503, 'Coconuts could not reach its server. Join again with the same link.') from None
                # The relay refused this Mac, so its keys are of no use.
                self._team_forget(room_id)
                reasons = {401: 'The invite link is used, past its end or removed. Ask for a new link.',
                           404: 'This company no longer exists.', 409: 'The company is full. It has 64 members.'}
                raise ServiceError(409, reasons.get(error.status, 'The Coconuts server refused the join. Ask for a new '
                                                                  'link.')) from None
            try:
                opened = self.team_helper.open_welcome(room_id, invite['secret'], welcome)
            except TeamFormatError as error:
                # A Mac without the space key cannot read or write the log, so it leaves the space (the contract).
                self._team_drop_membership(space, secrets)
                if error.code == 'unknown_version':
                    raise ServiceError(409, 'A newer Coconuts made this company. Update Coconuts, then join again.') from None
                raise ServiceError(409, 'This Mac could not open the invite, so it did not join the company. Ask for a '
                                        'new link.') from None
            # Each member makes invites, so the welcome names the admin that the Mac of the invite knew. The relay made
            # the first Mac of the space its admin, and the two must agree. A member that names itself in a welcome
            # would else get the rights of the admin on this Mac: its `remove`, `key`, `erase` and `chat` entries.
            try:
                admins = [row['member'] for row in self.team_relay.members(relay, room_id, secrets['token'])
                          if row.get('admin') is True]
            except TeamRelayError as error:
                if not error.temporary:
                    raise
                # The space stays `joining`, and the same link asks again with the same member and token.
                raise ServiceError(503, 'Coconuts could not reach its server. Join again with the same link.') from None
            if admins != [opened['admin']]:
                log.warning('coconut.team_log room %s: the welcome names another admin than the relay, so this Mac '
                            'leaves the room.', room_id[:8])
                self._team_drop_membership(space, secrets)
                raise ServiceError(409, 'This invite names another admin than the Coconuts server, so this Mac did not '
                                        'join the company. Ask the admin for a new link.')
            team_keys.write(self.root, room_id, member_key=secrets['member_key'], agreement_key=secrets['agreement_key'],
                            token=secrets['token'], keys={opened['epoch']: opened['key']})
            with self.transaction():
                # The admin sealed this name. The name of the link is only what the app shows before the join.
                self.team_store.update_room(
                    room_id, state=ACTIVE, admin=opened['admin'], name=opened['name'], epoch=opened['epoch'],
                    profile=json.dumps(dict(json.loads(space['profile']), **profile)))
                self._event(TEAM_EVENT, {'team': room_id})
        self._team_first_write(room_id)
        return self._team_answer(room_id)

    def team_leave(self, room_id: str) -> dict:
        """Leave a space. The Mac tells the other members, leaves at the relay, and deletes its copy and its keys.

        A failure of the relay stops the leave of an `active` space, because the Mac is still a member there. A
        `joining` space always goes: the Mac asks the relay, as for an `active` space, then deletes its copy and its keys.

        The relay deletes the kept entries of a member that leaves, but the other Macs already have a copy of its
        `member` entry. So the Mac first replaces that entry with a `delete` entry, when its helper works (see
        _team_retire_member). An admin leaves only a space without other members, and the relay then deletes the space.
        """
        from .service_base import ServiceError
        self._team_space(room_id)
        with self._team_operation, team_errors():
            # An operation before this one can have changed the space, for example a join that made it `active`.
            space = self._team_space(room_id)
            try:
                secrets = team_keys.read(self.root, room_id)
            except TeamKeysError:
                # Without its token, the Mac cannot tell the relay. Only its own copy remains to delete.
                secrets = None
            # The lock of the space holds from the `delete` entry to the end of the leave. Without it, the sync could
            # write the `member` entry again in the gap, the relay would delete that kept entry with the member, and
            # no `delete` entry would stay for the other Macs. When the relay does not answer the leave, the lock
            # goes, the space stays `active` and the Mac is still a member, so a later `member` entry is correct.
            with self._team_space_lock(room_id):
                if space['relay'] and secrets is not None and space['state'] in (ACTIVE, JOINING):
                    try:
                        if space['state'] == ACTIVE and space['admin'] != space['member']:
                            self._team_retire_member(space)
                        self.team_relay.remove_member(space['relay'], room_id, secrets['token'], space['member'], tries=2)
                    except TeamRelayError as error:
                        if space['state'] == JOINING:
                            # The relay never answered the join, and it can never answer, for example when the link
                            # named a server that does not exist. The space must not stay on the Space screen for ever.
                            # A relay that took the join keeps this Mac as a member without a Mac. No Mac shows that
                            # member, so the admin cannot remove it.
                            log.warning('coconut.team_log room %s: the relay did not take the leave of a join that did '
                                        'not finish, so this Mac removes only its copy. %s', room_id[:8], error)
                        elif error.status == 409:
                            raise ServiceError(409, 'The admin can leave the company only when no other member is in it.') from None
                        elif error.status not in (401, 404):
                            raise
                        # Else the relay no longer knows this Mac or the space, so the Mac is out already.
                self._team_forget(room_id)
        return {'room': room_id, 'left': True}

    def team_remove(self, room_id: str, member: str) -> dict:
        """The admin removes another member from the space (docs/team-log.md, "Member removal"). Three steps:

        1. Remove the open invites of the space on the relay, so that a link that is still open cannot bring the member
           back. The Mac keeps a record of each invite that it made (TeamStore.add_invite).
        2. Remove the member on the relay. The relay removes its token, closes its socket and deletes its kept entries.
           It also deletes every ticket of the space, also the tickets of the other members, which step 1 cannot name.
           A member that the relay no longer has, for example one that left without its `delete` entry, is no error.
        3. Write one kept `remove` entry with the member ID and the last name of the member. Each other Mac takes the
           member out from it (TeamStore._show_removal). The entry ID comes from the space and the member, so a repeat
           writes nothing new.

        Then the Mac makes the key change (TeamEpochs._team_change_key), so the removed member cannot read the later
        entries. A failure of the key change is no failure of the removal: the next pass of the space tries again.

        Each step is safe to repeat. A removal that stopped after a step finishes when the admin asks again, because
        the store keeps the member until the `remove` entry is in it. The answer is the space view.
        """
        from .service_base import ServiceError
        space = self._team_space(room_id)
        if space['state'] != ACTIVE:
            raise ServiceError(409, INACTIVE[space['state']])
        if not space['relay']:
            raise ServiceError(409, 'Remove a member of a local company with coconuts member remove.')
        if space['admin'] != space['member']:
            raise ServiceError(403, 'Only the admin of the company can remove a member.')
        if member == space['member']:
            raise ServiceError(409, 'This is your own Mac. To go out, leave the company.')
        with self.lock:
            known = isinstance(member, str) and HEX64.fullmatch(member) is not None and (
                self.team_store.member(room_id, member) is not None or self.team_store.removed(room_id, member))
        if not known:
            raise ServiceError(404, 'This member is not in the company.')
        with self._team_operation, team_errors():
            # An operation before this one can have changed the space.
            space = self._team_space(room_id)
            if space['state'] != ACTIVE:
                raise ServiceError(409, INACTIVE[space['state']])
            secrets = team_keys.read(self.root, room_id)
            self._team_close_invites(space, secrets['token'])
            self.team_relay.remove_member(space['relay'], room_id, secrets['token'], member, tries=2)
            with self._team_space_lock(room_id):
                # A write without an answer can be on the relay already. The read finds it.
                self._team_settle(room_id)
                entry_id = removal_entry(secrets['token'], room_id, member)
                with self.lock:
                    done = self.team_store.removed(room_id, member)
                    name = self.team_store.last_name(room_id, member)
                if not done:
                    fields = {'kind': 'remove', 'member': member}
                    if name:
                        fields['name'] = name
                    self._team_write(space, entry_id, True, fields, tries=2)
                log.info('coconut.team_log room %s: this Mac removed the member %s.', room_id[:8], member[:8])
                # The removal is complete. A key change that does not finish here finishes in a later pass.
                try:
                    self._team_change_key(room_id)
                except ROOM_ERRORS as error:
                    log.warning('coconut.team_log room %s: the key change waits for the next pass. %s', room_id[:8],
                                error)
                    self.team_wake()
        return self._team_answer(room_id)

    def _team_close_invites(self, space: dict, token: str) -> None:
        """Remove each recorded ticket of the space on the relay, whatever its saved end is, and forget its record
        after the answer.

        This Mac computes the end before it sends the ticket, and the relay starts its own count when it gets it. So a
        slow request, a repeat or another clock can keep a ticket open after its saved end. The relay answers 204 also
        for a ticket that it no longer has. A failure stops the removal before the member goes, and the record stays,
        so the repeat tries again. An invite of a version without the record ends by itself: the app makes each invite
        for one day.
        """
        with self.transaction():
            self.team_store.drop_old_invites(time.time())
        with self.lock:
            invites = self.team_store.invites(space['room'])
        for ticket_hash, _ in invites:
            self.team_relay.remove_ticket(space['relay'], space['room'], token, ticket_hash, tries=2)
            with self.transaction():
                self.team_store.drop_invite(space['room'], ticket_hash)

    def team_profile(self, room_id: str, data: dict) -> dict:
        """Change what the space sees for this Mac: its name, avatar and color. The Mac writes its `member` entry
        again with the next `rev`, as its first write does, and a failure of the relay is an error for the caller.

        The saved profile follows each accepted `member` entry of this Mac (TeamStore._follow_profile), so it is what
        the log has for this Mac. An earlier write without an answer can be on the relay with other values, so the
        Mac first reads the space back (TeamSync._team_settle). Only then does it take the fields that the caller
        leaves out from the profile. The lock of the space holds from that read to the end of the write, so the sync
        cannot write between them. A failure changes nothing on this Mac, and the person tries again.
        """
        from .service_base import ServiceError
        self._team_space(room_id)
        with self._team_operation, team_errors(), self._team_space_lock(room_id):
            self._team_settle(room_id)
            with self.lock:
                space = self.team_store.room(room_id)
            if space is None:
                raise ServiceError(404, 'This Mac is not in this company.')
            if space['state'] != ACTIVE:
                raise ServiceError(409, INACTIVE[space['state']])
            current = json.loads(space['profile'])
            profile = dict(current, **member_profile(data, current))
            # The accepted write of this Mac saves the profile in the same transaction.
            self._team_write(space, profile['entry'], True, member_payload(profile), tries=2)
        return self._team_answer(room_id)

    def team_sync_now(self) -> dict:
        """Read each space from the relay now, also a space that waits after a failure. Return the spaces."""
        with self._team_passes:
            # A pass that runs now can be past a space already, so the next pass is the one that counts.
            number = self._team_pass_started + 1
            self.team_wake(retry=True)
            if self._team_thread is not None:
                self._team_passes.wait_for(lambda: self._team_pass_ended >= number or self.stopping.is_set(),
                                           timeout=SYNC_WAIT_SECONDS)
            complete = self._team_pass_ended >= number
        return dict(self.team_rooms(), complete=complete)

    # Steps

    def _team_claim(self, room_id: str, keys: dict) -> dict:
        """What a Mac sends to make or join a space: its member ID, the hash of its token, and its proof."""
        proof = self.team_helper.proof(room_id, keys['token'], keys['member_key'])
        return {'member': keys['member'], 'hash': proof['hash'], 'proof': proof['proof']}

    def _team_first_write(self, room_id: str) -> None:
        """Write the `member` entry of this Mac now, and start a pass. When the write fails, the sync writes the
        entry later (TeamSync._team_announce)."""
        try:
            with self._team_space_lock(room_id):
                self._team_announce(room_id, force=True)
        except ROOM_ERRORS as error:
            self._team_status.setdefault(room_id, {})['error'] = room_error(error)
            log.warning('coconut.team_log room %s: the member entry waits for the next pass. %s', room_id[:8], error)
            self._team_tell_sync(room_id)
        self.team_wake()

    def _team_retire_member(self, space: dict) -> None:
        """Replace the `member` entry of this Mac with a `delete` entry, so each other Mac takes it out of its list.

        A member must always be able to leave. Without a working helper or space key, the Mac leaves without the
        `delete` entry, and the other Macs show it until the admin removes it (team_remove). The caller holds the lock
        of the space.
        """
        entry_id = json.loads(space['profile'])['entry']
        try:
            # The first `member` entry can be on the relay without an answer, so the Mac reads the space first. A
            # failure of the helper or of the key file in this read also lets the leave go on. A failure of the relay
            # stops the leave, and the person tries again.
            self._team_settle(space['room'])
            with self.lock:
                entry = self.team_store.entry(space['room'], entry_id)
            if entry is None or entry['kind'] != 'member':
                return
            self._team_write(space, entry_id, False, {'kind': 'delete'}, tries=2)
        except (TeamHelperError, TeamFormatError, TeamKeysError) as error:
            log.warning('coconut.team_log room %s: this Mac leaves without a delete entry, so the other Macs can '
                        'still show it. %s', space['room'][:8], error)

    def _team_drop_membership(self, space: dict, secrets: dict) -> None:
        """Leave a space that this Mac joined and cannot read. The keys stay only when the relay does not answer, so
        a later leave can ask again."""
        from .service_base import ServiceError
        try:
            self.team_relay.remove_member(space['relay'], space['room'], secrets['token'], space['member'], tries=2)
        except TeamRelayError as error:
            if error.temporary:
                raise ServiceError(503, 'This Mac could not open the invite, and it could not reach its server to '
                                        'leave the company. Leave the company on this Mac, then try again.') from None
        self._team_forget(space['room'])

    def _team_forget(self, room_id: str) -> None:
        """Delete what this Mac has of a space: the rows of the store first, then the key file."""
        with self.transaction():
            # The agents and the pages of the space go from the Library, and the shared pages of this Mac lose the space,
            # so the phone reads the list again.
            if self.team_store.shows(room_id):
                self._event('document.updated', {'team': room_id})
            self._event(TEAM_EVENT, {'team': room_id})
            self.team_store.remove_room(room_id)
        team_keys.remove(self.root, room_id)
        for state in (self._team_failures, self._team_status, self._team_announced, self._team_locks,
                      self._team_refusals, self._team_told):
            state.pop(room_id, None)
        self._team_retried.discard(room_id)
        self._team_unsure.discard(room_id)
        self._team_forget_epochs(room_id)
        self._team_socket_forget(room_id)
