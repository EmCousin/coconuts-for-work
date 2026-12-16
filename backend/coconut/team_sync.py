"""Copy the log of each space from the relay into the store (docs/team-log.md, "Mac").

One thread reads the new entries of each active space after the `seq` that the store saved. The helper opens the
bodies, and TeamStore.accept applies the rules of the contract. The thread also writes the `member` entry of this
Mac when the log has none.

`team_wake` starts a pass at once: a space operation calls it, and so does the socket of a space (team_socket.py),
which only says that the log has new entries. The timer reads a space with an open socket only every few minutes, and
a space without one every POLL_SECONDS. A space whose relay does not answer waits longer after each failure, up to 15
minutes.

No call to the relay or to the helper holds the service lock. The lock of a space keeps two threads from reading or
writing the same space at one time, and it is held for one request, not for a whole pass.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import json
import logging
import sqlite3
import threading
import time

from . import team_keys
from .team_helper import TeamFormatError, TeamHelperError, TeamHelperMissing
from .team_keys import TeamKeysError
from .team_relay import TIMEOUT_SECONDS, TeamRelayError
from .team_store import (ACTIVE, BOT_DIRECTS_EVENT, DIRECTS_EVENT, DROPPED, GONE, JOINING, PENDING,
                         REFUSED, REMOVED, SKIPPED, direct_fields, read_entry)

POLL_SECONDS = 30
MAX_WAIT_SECONDS = 900
# The thread writes the `member` entry of this Mac again at most this often, when the log does not show it.
ANNOUNCE_SECONDS = 300
# What can fail for one space without a fault of this code: the relay, the helper, or the key file of the space.
ROOM_ERRORS = (TeamRelayError, TeamHelperError, TeamFormatError, TeamKeysError)
# What TeamStore.accept can raise for the data of one entry, when a check of the store misses a value. The Mac drops
# that entry. A database failure, for example a full disk, is not here: it stops the answer, so no entry gets lost.
DATA_ERRORS = (ValueError, TypeError, OverflowError, sqlite3.DataError, sqlite3.InterfaceError)
# The error of a space that failed for a defect of this code. The log has the reason, and the app needs no more.
DEFECT = 'Coconuts could not update this company. It tries again later.'
# The event of each transaction that changes what the Space screen of the app shows. GET /v1/updates then has
# `team_changed`.
TEAM_EVENT = 'team.updated'
# What a person reads when a space is not active on this Mac.
INACTIVE = {JOINING: 'This Mac did not finish its join. Join again with the same link.',
            REMOVED: 'This Mac is no longer in the company.',
            GONE: 'This company no longer exists.'}

log = logging.getLogger(__name__)


def utc_now() -> str:
    """The time of this Mac in ISO 8601, as the `at` of a payload."""
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def encode_payload(fields: dict, rev: int, at: str) -> bytes:
    """The payload of an entry of this Mac. JSON without ASCII escapes, so text outside ASCII does not grow."""
    return json.dumps(dict(fields, rev=rev, at=at), ensure_ascii=False, separators=(',', ':')).encode()


def room_error(error: Exception) -> str:
    """What a person reads about a failure of the helper, the key file or the relay: what happened and what to do,
    without a word of the code. The log of the service keeps the technical reason."""
    if isinstance(error, TeamHelperMissing):
        return 'Update Coconuts on this Mac, then try again.'
    if isinstance(error, (TeamHelperError, TeamFormatError)):
        return 'Coconuts on this Mac could not finish this step. Try again later.'
    if isinstance(error, TeamKeysError):
        return 'This Mac can no longer read the company. Leave the company on this Mac, then join again.'
    if isinstance(error, TeamRelayError):
        if error.temporary:
            return 'Coconuts could not reach its server. Try again later.'
        if error.status == 401:
            return 'This Mac is no longer in the company.'
        if error.status == 404:
            return 'This company no longer exists.'
        return 'The Coconuts server refused this step. Try again later.'
    return DEFECT


def member_payload(profile: dict) -> dict:
    """The fields of the `member` entry of this Mac, from the profile of its space. `bot_only` marks a Mac without a
    person, so the other Macs do not count it as a person. This Mac never writes `direct`, the mark of an older person's
    Mac whose app knew direct messages."""
    return {'kind': 'member', 'name': profile['name'], 'avatar': profile['avatar'], 'color': profile['color'],
            'agreement': profile['agreement'], 'bot_only': True}


def retry_delay(failures: int) -> int:
    """The seconds that a space waits after this many failures in a row: 60, 120, 240, 480, then 900."""
    return min(POLL_SECONDS * 2 ** min(failures, 10), MAX_WAIT_SECONDS)


def first_key(secrets: dict) -> int:
    """The first epoch for which the key file of a space has a space key."""
    return min(map(int, secrets['keys']), default=0)


class TeamSync:
    def _init_team_sync(self):
        self._team_wake = threading.Event()
        self._team_thread = None
        self._team_locks: dict[str, threading.Lock] = {}
        # For each space with a failure: how many in a row, and the monotonic time of the next try.
        self._team_failures: dict[str, tuple[int, float]] = {}
        # What the last pass did for each space: `synced_at` and `error`. It is the state of this process only.
        self._team_status: dict[str, dict] = {}
        # The spaces whose waiting bodies this process tried again.
        self._team_retried: set[str] = set()
        self._team_announced: dict[str, float] = {}
        # The spaces with a write that got no answer. The relay can have that write, so the next write reads first.
        self._team_unsure: set[str] = set()
        # For each space: the sync error and the refused writes that the app last got an event for (_team_tell_sync).
        self._team_told: dict[str, tuple] = {}
        # The number of the pass that started last and of the pass that ended last. See team_sync_now.
        self._team_passes = threading.Condition()
        self._team_pass_started = self._team_pass_ended = 0

    def _start_team_sync(self):
        self._team_thread = threading.Thread(target=self._team_loop, name='coconut-team-sync', daemon=True)
        self._team_thread.start()

    def _close_team_sync(self):
        """Stop the thread. The caller set `stopping` first. A request to the relay ends after its timeout."""
        self._team_wake.set()
        with self._team_passes:
            self._team_passes.notify_all()
        if self._team_thread:
            self._team_thread.join(timeout=20)

    def team_wake(self, retry: bool = False, room: str | None = None) -> None:
        """Start a pass now. With `retry`, also the spaces that wait after a failure try again. With `room`, the pass
        must read only that space beyond the spaces that are due: its socket told of new entries."""
        if retry:
            self._team_failures.clear()
        self._team_note_wake(room)
        self._team_wake.set()

    def _team_space_lock(self, space: str) -> threading.Lock:
        return self._team_locks.setdefault(space, threading.Lock())

    def _team_loop(self):
        while not self.stopping.is_set():
            with self._team_passes:
                self._team_pass_started += 1
                number = self._team_pass_started
            try:
                # Each pass, also one without a space, drops the saved answers of the space writes past their time.
                self.team_drop_old_replies()
                self.team_sync_pass()
            except Exception:
                if self.stopping.is_set():
                    return
                log.exception('The sync of the team log failed. The next pass tries again.')
            with self._team_passes:
                self._team_pass_ended = number
                self._team_passes.notify_all()
            self._team_wake.wait(POLL_SECONDS)
            self._team_wake.clear()

    def team_sync_pass(self) -> None:
        """Read the new entries of each active space once. A space that failed waits for its next try, and a space
        with an open socket waits for its socket or for its long interval (TeamSocket._team_due)."""
        every, woken = self._team_take_wakes()
        with self.lock:
            spaces = {space['room']: bool(space['relay']) for space in self.team_store.rooms()
                      if space['state'] == ACTIVE}
        self._team_socket_watch([room for room, remote in spaces.items() if remote])
        for space in spaces:
            if self.stopping.is_set():
                return
            failures, due = self._team_failures.get(space, (0, 0))
            # A space with kept entries to write again with a new space key reads at each pass (TeamEpochs).
            if time.monotonic() < due or not (self._team_due(space, every, woken) or space in self._team_busy):
                continue
            try:
                self.team_sync_room(space)
            except Exception as error:
                # Also a defect of this code fails only this space until its next try, so the other spaces go on.
                with self.lock:
                    left = self.team_store.room(space) is None
                if left:
                    # The person left the space while the pass read it.
                    continue
                delay = retry_delay(failures + 1)
                self._team_failures[space] = (failures + 1, time.monotonic() + delay)
                if isinstance(error, ROOM_ERRORS):
                    self._team_status.setdefault(space, {})['error'] = room_error(error)
                    log.warning('coconut.team_log room %s: %s The next try is in %d seconds.', space[:8], error, delay)
                else:
                    self._team_status.setdefault(space, {})['error'] = DEFECT
                    log.exception('coconut.team_log room %s: the sync failed. The next try is in %d seconds.',
                                  space[:8], delay)
            else:
                self._team_failures.pop(space, None)
                self._team_status[space] = {'synced_at': utc_now(), 'error': None}
                self._team_socket_read(space)
            self._team_tell_sync(space)

    def _team_tell_sync(self, room_id: str) -> None:
        """Add TEAM_EVENT when the sync error or the refused writes of a space changed: they appear, change or clear.

        The Space screen shows both, and a pass can change them without a change of a member, an agent or the state of
        the space. A pass with the same error or the same refusals as the last event adds none. The state is of this
        process only, as `_team_status` is.

        `_team_told` changes only after the event commits. When the database write fails, the next pass tries the
        event again, so the app never keeps an old error state. A failure fails no other space. A space that the
        person left gets no event and keeps no state here.
        """
        seen = (self._team_status.get(room_id, {}).get('error'),
                tuple(sorted((entry, refusal['reason']) for entry, refusal in self._team_refusals.get(room_id, {}).items())))
        if self._team_told.get(room_id, (None, ())) == seen:
            return
        try:
            with self.transaction():
                # The person can have left the space while the pass read it.
                present = self.team_store.room(room_id) is not None
                if present:
                    self._event(TEAM_EVENT, {'team': room_id})
        except sqlite3.Error:
            log.exception('coconut.team_log room %s: the event of the sync state did not save. The next pass tries '
                          'again.', room_id[:8])
            return
        if present:
            self._team_told[room_id] = seen
        else:
            self._team_told.pop(room_id, None)

    def team_sync_room(self, room: str) -> None:
        """Read the space until the store has each entry of the relay, and take each new space key (TeamEpochs). Then
        make sure that the log shows this Mac, that the admin made the key change after a removal, that the log has the
        agents and the pages that this Mac shares (TeamPages._team_publish), and that each kept entry of this Mac has the
        space key of its epoch. No person is at this Mac, so it writes no `usage` entry."""
        lock = self._team_space_lock(room)
        with lock:
            with self.lock:
                space = self.team_store.room(room)
            if space is None:
                return
            if not space['relay']:
                self._team_publish(room)
                return
        if room not in self._team_retried:
            with lock:
                self._team_retry_waiting(room)
            self._team_retried.add(room)
        more = True
        while more and not self.stopping.is_set():
            with lock:
                more = self._team_read(room)
        with lock:
            # A new space key opens the bodies that wait for it. Then the read is at the end of the space, so each
            # `member` entry that the relay has is in the store now.
            self._team_take_keys(room)
            if not more:
                self._team_retry_directs(room)
            self._team_announce(room)
            self._team_change_key(room)
            self._team_publish(room)
            self._team_write_again(room)

    def _team_read(self, room_id: str) -> bool:
        """Read one answer of the relay after the saved `seq`, and store it. Return True when the relay has more."""
        with self.lock:
            space = self.team_store.room(room_id)
        if space is None or space['state'] != ACTIVE:
            return False
        secrets = team_keys.read(self.root, room_id)
        try:
            answer = self.team_relay.read(space['relay'], room_id, secrets['token'], space['seq'])
        except TeamRelayError as error:
            if error.status not in (401, 404):
                raise
            # 401: the token of this Mac is no longer a member's. 404: the relay has no such space. The copy stays.
            state = REMOVED if error.status == 401 else GONE
            with self.transaction():
                # The Library shows a space only while it is active: the space pages and agents of the space, and the space
                # in the spaces of a page of this Mac. So the phone reads the list again.
                if self.team_store.shows(room_id):
                    self._event('document.updated', {'team': room_id})
                self._event(TEAM_EVENT, {'team': room_id})
                self.team_store.update_room(room_id, state=state)
            log.warning('coconut.team_log room %s: the relay answered %d. The room is now %s on this Mac.',
                        room_id[:8], error.status, state)
            return False
        entries = answer['entries']
        if not entries:
            return False
        opened = self.team_helper.open(room_id, secrets['keys'], entries)
        entries = [dict(entry, body=base64.b64decode(entry['body'])) for entry in entries]
        # The checks of the text and the boxes of the direct messages run here, before the transaction and without
        # the lock of the service.
        opened = [self._team_prepare(room_id, entry, result) for entry, result in zip(entries, opened)]
        opened = self._team_open_directs(space, secrets, entries, opened)
        first_epoch = first_key(secrets)
        results = []
        with self.transaction():
            current = self.team_store.room(room_id)
            # Another thread left the space, or already stored this answer.
            if current is None or current['state'] != ACTIVE or current['seq'] != space['seq']:
                return False
            for entry, result in zip(entries, opened):
                results.append((entry, *self._team_accept(current, entry, result, first_epoch)))
            self.team_store.update_room(room_id, seq=entries[-1]['seq'])
            self._team_tell(room_id)
        self._team_report(room_id, results)
        return answer['last'] > entries[-1]['seq']

    def _team_retry_waiting(self, room_id: str) -> None:
        """Try again the bodies that this Mac could not open. An update of Coconuts starts the service again, so this
        runs once for each space after each start. A new space key runs it too (TeamEpochs._team_take_keys). The caller
        holds the lock of the space."""
        after = 0
        while not self.stopping.is_set():
            with self.lock:
                space = self.team_store.room(room_id)
                waiting = self.team_store.pending(room_id, after) if space else []
            if not waiting:
                return
            after = waiting[-1]['seq']
            secrets = team_keys.read(self.root, room_id)
            opened = [self._team_prepare(room_id, entry, result)
                      for entry, result in zip(waiting, self.team_helper.open(room_id, secrets['keys'], [
                          dict(entry, body=base64.b64encode(entry['body']).decode()) for entry in waiting]))]
            opened = self._team_open_directs(space, secrets, waiting, opened)
            first_epoch = first_key(secrets)
            results = []
            with self.transaction():
                current = self.team_store.room(room_id)
                if current is None:
                    return
                for entry, result in zip(waiting, opened):
                    outcome, reason = self._team_accept(current, entry, result, first_epoch)
                    if outcome != PENDING:
                        self.team_store.drop_pending(room_id, entry['id'])
                    results.append((entry, outcome, reason))
                self._team_tell(room_id)
            self._team_report(room_id, results)

    def _team_prepare(self, room_id: str, entry: dict, opened: dict) -> dict:
        """read_entry for one entry, the part of the reading rules without the database. The caller holds no lock of
        the service.

        This part touches no database, so an error can come only from the data of the entry or from a defect of the
        code. Each error drops only this entry, so one entry never stops a space. _team_accept keeps DATA_ERRORS,
        because a database failure there must drop no entry.
        """
        try:
            return read_entry(opened)
        except Exception as error:
            log.exception('coconut.team_log room %s: the store cannot take the entry %s at seq %d.', room_id[:8],
                          entry['id'], entry['seq'])
            return {'error': type(error).__name__}

    def _team_open_directs(self, space: dict, secrets: dict, entries: list[dict], opened: list[dict]) -> list[dict]:
        """Open the boxes of the `direct` entries of one answer of the relay (docs/team-log.md, "Rules for a Mac that
        reads a `direct` entry"). The caller holds no lock of the service and no transaction.

        The pair key of an entry of another member takes the agreement key of the newest valid `member` entry of the
        writer that this Mac has at that point: the one of the store, then each `member` entry before it in the answer.
        An own entry tries the key of each other member, because the Mac does not know for whom it wrote when the
        store lacks the write: after a stop between the write to the relay and the write to the store, or when the
        store is behind the relay. Each `direct` entry gets `direct` in its result: the other member of the chat, the
        text, the reply, the agent of a chat with an agent, and the page (see _team_open_boxes), when a box opens and its
        fields fit, else None. TeamStore.accept then shows or removes the message. The agents of this Mac answer in a
        direct chat, so it opens each box (docs/team-log.md, "The Mac with no person").

        The relay gives a replaced `member` entry at the `seq` of its newest write, so a read from an earlier position
        can meet a direct entry before the `member` entry that it needs. Such an entry gets `wait`: an entry of a
        writer without a `member` entry at that point, and an own entry that no key of the known members opened. The
        store keeps the wait, and _team_retry_directs tries the entry once more at the end of the read.
        """
        room_id, own = space['room'], space['member']
        with self.lock:
            keys = {member['member']: (member['entry'], member['agreement'])
                    for member in self.team_store.members(room_id)}
            # A write that the store has already, for example an own write that the sync reads back, needs no try.
            stored = {(entry, seq) for entry, seq in self.db.execute(
                'SELECT id, seq FROM team_entries WHERE room=? AND id IN (SELECT value FROM json_each(?))',
                (room_id, json.dumps([entry['id'] for entry in entries])))}
        opened = list(opened)
        boxes = {}
        for index, (entry, result) in enumerate(zip(entries, opened)):
            fields = result['read'][1] if result.get('read') else None
            if fields is None:
                continue
            writer = entry['member']
            if fields['kind'] == 'member' and result.get('shown'):
                keys[writer] = (entry['id'], result['shown']['agreement'])
            elif keys.get(writer, (None,))[0] == entry['id']:
                # The `member` entry of the writer no longer fits, or a `delete` entry replaced it.
                keys.pop(writer)
            if fields['kind'] != 'direct':
                continue
            opened[index] = dict(result, direct=None)
            if (entry['id'], entry['seq']) in stored:
                continue
            others = [writer] if writer != own else [member for member in keys if member != own]
            boxes[index] = (entry['id'], writer, fields.get('box'), {other: keys[other][1] for other in others
                                                                       if other in keys})
            # The key that the entry needs can come later in the read.
            if writer != own and writer not in keys:
                opened[index]['wait'] = True
        for index, direct in self._team_open_boxes(room_id, own, secrets, boxes).items():
            if direct is not None:
                opened[index]['direct'] = direct
            elif entries[index]['member'] == own:
                opened[index]['wait'] = True
        return opened

    def _team_open_boxes(self, room_id: str, own: str, secrets: dict, boxes: dict) -> dict:
        """Open boxes with the helper. `boxes` maps a key of the caller to the entry ID, the writer, the box, and the
        public agreement key of each member to try. The result maps each key to what the box gave this Mac (the other
        member of the chat, the text, the reply, the agent and the page), or to None. The caller holds no lock and no
        transaction.

        This Mac keeps only a message with `bot`: the chats of its agents. It reads `page` only in a message of another
        member, the person. It reads no reaction and no typing sign: its agents never see one (docs/team-log.md,
        "Reactions")."""
        asks = [(key, other, {'entry': entry, 'writer': writer, 'other': other, 'agreement': agreement, 'box': box})
                for key, (entry, writer, box, others) in boxes.items() if isinstance(box, str)
                for other, agreement in others.items()]
        results = dict.fromkeys(boxes)
        if not asks:
            return results
        answers = self.team_helper.open_direct(room_id, secrets['agreement_key'], own, [ask for _, _, ask in asks])
        for (key, other, ask), answer in zip(asks, answers):
            if results[key] is not None or 'plaintext' not in answer:
                continue
            # A message of another member is for this Mac. An own message names the member that it is for.
            mine = ask['writer'] == own
            shown = direct_fields(answer['plaintext'], other if mine else own, page=not mine)
            if shown is not None and shown['bot'] is not None:
                results[key] = dict(shown, member=other)
        return results

    def _team_retry_directs(self, room_id: str) -> None:
        """Try each waiting `direct` entry of the space one more time, at the end of a read, with the members that the
        store has now: an entry of another member with the key of that member, an own entry with the key of each other
        member. Then the wait goes, also for an entry that does not open and for a writer that still has no `member`
        entry. A message that shows now is history, so it adds the event of its chat and no notification. The caller
        holds the lock of the space."""
        with self.lock:
            space = self.team_store.room(room_id)
            if space is None or space['state'] != ACTIVE:
                return
            waiting = self.team_store.direct_waits(room_id)
            if not waiting:
                return
            keys = {member['member']: member['agreement'] for member in self.team_store.members(room_id)}
        own = space['member']
        boxes = {}
        for entry in waiting:
            others = [entry['member']] if entry['member'] != own else [member for member in keys if member != own]
            boxes[entry['id']] = (entry['id'], entry['member'], json.loads(entry['payload']).get('box'),
                                  {other: keys[other] for other in others if other in keys})
        results = self._team_open_boxes(room_id, own, team_keys.read(self.root, room_id), boxes)
        with self.transaction():
            for entry in waiting:
                self.team_store.end_wait(room_id, entry, results[entry['id']])
            self._team_tell(room_id)

    def _team_accept(self, space: dict, entry: dict, opened: dict, first_epoch: int) -> tuple[str, str | None]:
        """TeamStore.accept for one entry, in a savepoint of the transaction of the caller.

        A data error of one entry drops that entry, and the savepoint takes back what `accept` wrote of it. Without
        this, the answer would roll back, `seq` would stay, and each later pass would fail on the same entry.
        """
        self.db.execute('SAVEPOINT team_entry')
        try:
            result = self.team_store.accept(space, entry, opened, first_epoch)
        except DATA_ERRORS as error:
            self.db.execute('ROLLBACK TO team_entry')
            log.exception('coconut.team_log room %s: the store cannot take the entry %s at seq %d.', space['room'][:8],
                          entry['id'], entry['seq'])
            result = DROPPED, type(error).__name__
        self.db.execute('RELEASE team_entry')
        return result

    def _team_tell(self, room_id: str) -> None:
        """Add one event when the entries of this transaction changed what the phone shows of the space.

        The phone learns of a local page from its `document.*` event in GET /v1/updates, so a change of the space
        pages or agents of the Library uses the same type. A change of the members or of the agents of the space adds
        TEAM_EVENT for the Space screen. Each type is in the
        `known` set of GET /v1/updates, so an event does not make a phone of today read the whole state again. No phone
        of this Mac gets a notification of a fresh direct message of the log, so the list of those goes.
        The caller holds the transaction.
        """
        if room_id in self.team_store.touched:
            self.team_store.touched.discard(room_id)
            self._event('document.updated', {'team': room_id})
        changed = room_id in self.team_store.changed
        if changed:
            self.team_store.changed.discard(room_id)
            self._event(TEAM_EVENT, {'team': room_id})
        if room_id in self.team_store.triggered:
            # The turn thread reads the triggers (TeamStore.answers) after the commit.
            self.team_store.triggered.discard(room_id)
            self._team_turns_due()
        # A direct chat has its own event: with the other member for a chat of two people, and with the space agent ID for
        # a chat with an agent.
        for member in sorted(member for space, member in self.team_store.directed if space == room_id):
            self.team_store.directed.discard((room_id, member))
            self._event(DIRECTS_EVENT, {'team': room_id, 'member': member})
        for agent in sorted(agent for space, agent in self.team_store.bot_directed if space == room_id):
            self.team_store.bot_directed.discard((room_id, agent))
            self._event(BOT_DIRECTS_EVENT, {'team': room_id, 'bot': f't-{room_id}-{agent}'})
        self.team_store.fresh_directs.pop(room_id, None)
        # A notice of the board of an older Mac is kept in the log. It shows nowhere and notifies nobody.
        self.team_store.fresh_notices.pop(room_id, None)

    def _team_report(self, room_id: str, results: list) -> None:
        """Write a log line for each entry that the Mac dropped or refused, and one for those that it skipped or
        keeps. An ID is no secret: the relay sees each one."""
        for entry, outcome, reason in results:
            if outcome in (DROPPED, REFUSED):
                log.warning('coconut.team_log room %s: %s the entry %s at seq %d of member %s (%s).', room_id[:8],
                            outcome, entry['id'], entry['seq'], entry['member'][:8], reason)
        for outcome, text in ((PENDING, 'keeps %d bodies that it cannot open yet'),
                              (SKIPPED, 'skipped %d entries from before it joined')):
            count = sum(result[1] == outcome for result in results)
            if count:
                log.warning('coconut.team_log room %s: this Mac ' + text + '.', room_id[:8], count)

    def _team_announce(self, room_id: str, force: bool = False) -> None:
        """Write the `member` entry of this Mac when the store shows no member for it, or a member without the mark
        `bot_only` or with the mark `direct` (member_payload).

        A Mac writes this entry after it makes or joins a space. This check also writes it after a stop between the
        join and the write, after a leave that the relay did not answer, and one time after an update gives this Mac the
        mark `bot_only`. The row of the store keeps both marks, so a pass after the write writes nothing.
        """
        with self.lock:
            space = self.team_store.room(room_id)
            own = self.team_store.member(room_id, space['member']) if space is not None else None
            shown = own is not None and bool(own['bot_only']) and not own['direct']
        if space is None or space['state'] != ACTIVE or shown:
            return
        last = self._team_announced.get(room_id)
        if not force and last is not None and time.monotonic() - last < ANNOUNCE_SECONDS:
            return
        self._team_announced[room_id] = time.monotonic()
        profile = json.loads(space['profile'])
        self._team_write(space, profile['entry'], True, member_payload(profile))

    def _team_write(self, space: dict, entry_id: str, kept: bool, fields: dict, tries: int = 1,
                    direct: dict | None = None, epoch: int | None = None, deadline: float | None = None,
                    check=None) -> None:
        """Seal an entry of this Mac, write it to the relay, and put it into the store.

        A write with an entry ID that the store has replaces that entry, with the next `rev`. The caller holds the
        lock of the space. `direct` is what the box of a `direct` entry holds for this Mac: the other member of the
        chat, the text, the reply, the agent and the page. The store does not open an own box again. The body has the
        epoch of the space, or `epoch`: a `key` entry has the epoch before its new one (TeamEpochs).
        """
        if space['relay']:
            epoch = space['epoch'] if epoch is None else epoch
            secrets = team_keys.read(self.root, space['room'])
            key = secrets['keys'].get(str(epoch))
            if key is None:
                raise TeamKeysError('This Mac has no room key for its epoch.')
            self._team_settle(space['room'])
        with self.lock:
            existing = self.team_store.entry(space['room'], entry_id)
        payload = encode_payload(fields, (existing['rev'] if existing else 0) + 1, utc_now())
        if not space['relay']:
            with self.transaction():
                current = self.team_store.room(space['room'])
                if current is not None:
                    self._team_accept_local(current, entry_id, kept, payload, existing)
            return
        body = self.team_helper.seal(space['room'], entry_id, epoch, key, secrets['member_key'], payload)
        if check is not None:
            # A stop blocks the next write. It cannot recall a write already sent to the relay, as with text replies.
            check(refresh=fields['kind'] == 'message')
        if deadline is not None and time.monotonic() + TIMEOUT_SECONDS > deadline:
            from .service_base import ServiceError
            raise ServiceError(503, 'The file delivery needs more time. Try again.')
        try:
            position = self.team_relay.write(space['relay'], space['room'], secrets['token'], entry_id, kept, body, tries=tries)
        except TeamRelayError as error:
            if error.status == 0:
                self._team_unsure.add(space['room'])
            raise
        entry = dict(position, id=entry_id, member=space['member'], at=int(time.time() * 1000), kept=kept, body=b'')
        opened = read_entry({'epoch': epoch, 'payload': payload})
        if fields['kind'] == 'direct':
            opened['direct'] = direct
        with self.transaction():
            current = self.team_store.room(space['room'])
            if current is not None:
                # The sync reads this write again later. The store then has it already.
                self.team_store.accept(current, entry, opened)
                self._team_tell(space['room'])

    def _team_accept_local(self, space, entry_id, kept, payload, existing=None):
        """Apply this host's entry in the caller's transaction, using the same views as a shared company."""
        seq = space['seq'] + 1
        entry = dict(seq=seq, first=existing['first'] if existing else seq, id=entry_id, member=space['member'],
                     at=int(time.time() * 1000), kept=kept, body=b'')
        self.team_store.accept(space, entry, read_entry({'epoch': 0, 'payload': payload}))
        self.team_store.update_room(space['room'], seq=seq)
        self._team_tell(space['room'])

    def _team_settle(self, room_id: str) -> None:
        """Read the space to its end when a write of this Mac got no answer. The relay can have that write. Without
        this read, the next write could repeat its `rev`, or a leave could miss its `member` entry. The caller holds
        the lock of the space."""
        if room_id in self._team_unsure:
            while self._team_read(room_id):
                pass
            self._team_unsure.discard(room_id)
