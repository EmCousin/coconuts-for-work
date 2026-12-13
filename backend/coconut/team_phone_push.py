"""Notifications for the phones of the members of this Mac (docs/team-log.md, "Phones of a Mac with no person").

With the setting `team-phones`, a phone of a member registers its APNs or FCM token through `GET /v1/push/config`
and `PUT /v1/device/push`. The environment of an Android phone is `fcm`. Both use the same sealed route, so the Mac
needs no provider credentials. `DELETE /v1/device/push` forgets the registration.

When an agent writes into the chat of a member (`_phone_write` with another writer), the message waits 2 seconds, as
the level `every` of push_schedule waits. Then each enabled device of that member gets one notification, unless the
member read the chat up to the message. The payload has the fields of a direct message of a space agent on a person's
Mac (push.py, `_payload`): the alert with the name of the agent and the text, `thread-id`, `coconut` and `navigate`, so
the Exact app opens the chat on a tap. With a relay route, the Mac seals the payload with `<data>/push/sender.key`
(RelayTransport), and the payload has the badge: the count of unread chats of the member. A phone without a route
gets no notification: the Mac does not send to Apple itself.

The waiting messages live in memory: a restart in the 2 seconds before a send loses that notification. A send that
fails for a time goes again, up to 5 times, with the same notification ID and the same sealed bytes and expiry, so the
relay sends it at most once (relay/src/device.js refuses another request with that ID). A phone whose sealing fails
goes again on its own, and the other phones go on. A token
that Apple or the relay no longer knows loses its registration.

A question for a member is a GitHub issue now (docs/issues.md), so this Mac notifies no question and no blocker: a
message of an agent in the chat of the member is the one item. The member has the notification settings of
notification_settings.py, the same on each of its phones, in the file
`<data>/members/<member>/notifications.json` (_push_settings): the pause and `agents`, which
notification_settings.notifies no longer reads (it answers true). Each phone has its work hours (push_schedule.py,
`push_schedules`): outside them a message waits in memory for their next opening and is decided again then, or at once
when the phone changes its work hours, so a restart loses it. Each try reads the settings again. GET
/v1/state/settings, PUT /v1/settings/notifications and GET /v1/device/push serve them.

A phone that shows a chat names it with each read of updates (`viewing`, the chat ID of `navigate`) and with each
read mark of the chat. A message of an agent in the chat that a phone shows waits HOLD seconds from the message for
that phone only. In that time the app shows the message and marks it read, so nothing notifies. Else it notifies then.
The other phones of the member notify after SETTLE, as before. The chat of each phone lives in memory only
(_push_views).
"""
from __future__ import annotations

import hashlib
import heapq
import json
import logging
import math
import re
import threading
import time
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from .notification_settings import changed, normalized, notifies
from .pairing import device_for_token
from .push_schedule import in_window, next_opening, of_device, registered
from .push_relay import RelayTransport, chat_location, direct_target, direct_thread, message_alert, validate_route
from .service_base import ServiceError
from .team_directs import MAIN
from .team_store import ACTIVE
from .team_turns import SAID, reply_entry

# The same tables as PushDelivery (push.py): a Mac keeps one form of each.
SCHEMA = '''
CREATE TABLE IF NOT EXISTS push_devices (
    device_id TEXT PRIMARY KEY, token TEXT NOT NULL, environment TEXT NOT NULL,
    enabled INTEGER NOT NULL, updated REAL NOT NULL, UNIQUE(token, environment));
CREATE TABLE IF NOT EXISTS push_routes (device_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS push_schedules (device_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
'''
# The notification settings that a member has: a member has no chat of people, no GitHub and no Gmail, so the answer
# has null for `people`, `keywords`, `github` and `mail`, and a change of them answers 400.
SETTINGS = ('paused_until', 'agents')
SETTINGS_FILE = 'notifications.json'
SETTLE = 2
# A chat is on the screen of a phone while its read of updates with `viewing` runs, and VIEW_GAP seconds after that read
# ends: the app starts the next read 0.1 seconds after an answer, or after it read the chats that changed. The app shows
# a new message and marks it read in about four calls through the relay after the read ends, so HOLD seconds from the
# message leave room for a slow network.
VIEW_GAP = 5
HOLD = 5
# The `kept` of the item of a phone that shows the chat: a new work hours of the phone moves only the items that wait for
# the work hours (_push_register), not this one.
HELD = 'held'
TRIES = 5
LIFETIME = 86400


class Place(tuple):
    """The space and the member of a device (TeamPhones.phone_member), with the device ID in `device`."""
    device = ''


class TeamPhonePush:
    """The notifications of TeamPhones. Service has this class before TeamPhones."""

    def _init_team_phones(self, phones: bool) -> None:
        super()._init_team_phones(phones)
        if not phones:
            return
        self.db.executescript(SCHEMA)
        self._push_relay = RelayTransport(self.root)
        # (time, number, space, member, bot entry, message entry, device or None, tries[, what the first try made])
        self._push_due: list[tuple] = []
        self._push_number = 0
        self._push_wake = threading.Condition()
        # The chat that each device shows: [chat ID, the end of its newest read of updates, or inf while it runs].
        self._push_views: dict[str, list] = {}
        threading.Thread(target=self._push_run, name='coconut-phone-push', daemon=True).start()

    def phone_member(self, token: str, peer: str) -> tuple[str, str]:
        place = Place(super().phone_member(token, peer))
        with self.lock:
            place.device = device_for_token(self.db, token, peer)
        return place

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        if (method, path) == ('GET', '/v1/push/config'):
            return {**self._push_relay.configuration(), **self._push_path(place.device), 'fcm': True}
        if (method, path) == ('PUT', '/v1/device/push'):
            return self._phone_replay(place[1], repeat, method, path, data,
                                      lambda: self._push_register(place.device, data))
        if (method, path) == ('GET', '/v1/device/push'):
            # What the Notifications screen reads: the work hours of this phone (PushDelivery.status).
            with self.lock:
                row = self.db.execute('SELECT enabled FROM push_devices WHERE device_id=?', (place.device,)).fetchone()
                return {'registered': bool(row and row[0]), 'configured': self._push_configured(),
                        'schedule': of_device(self.db, place.device)}
        if (method, path) == ('DELETE', '/v1/device/push'):
            # Notifications off on the phone: the Mac forgets its token, its relay route and its work hours
            # (PushDelivery.unregister).
            with self.transaction():
                for table in ('push_devices', 'push_routes', 'push_schedules'):
                    self.db.execute(f'DELETE FROM {table} WHERE device_id=?', (place.device,))
            self._push_drop(place.device)
            return {'registered': False, 'configured': self._push_configured()}
        if (method, path) == ('GET', '/v1/state/settings'):
            # A member chooses no model (`main_agent` is false), so the answer has none.
            with self.lock:
                return {'bots': [], 'model_catalog': None, 'notifications': self._push_settings(place[1])}
        if (method, path) == ('PUT', '/v1/settings/notifications'):
            return self._phone_replay(place[1], repeat, method, path, data,
                                      lambda: self._push_settings(place[1], data))
        if method == 'GET' and path in ('/v1/settings/github', '/v1/settings/google'):
            # A member has no sign-in of its own, so the app shows no GitHub and no Gmail row.
            return {'connected': False}
        if (method, path) == ('GET', '/v1/updates') and self.team_phones:
            # The chat on the screen of this phone while this read runs (_push_open). The entry of a read without
            # `viewing` goes when the read ends.
            view = [str(data.get('viewing') or ''), math.inf]
            with self._push_wake:
                self._push_views[place.device] = view
            try:
                return super().phone_request(method, path, data, place, repeat)
            finally:
                with self._push_wake:
                    view[1] = time.time()
                    if not view[0] and self._push_views.get(place.device) is view:
                        del self._push_views[place.device]
        answer = super().phone_request(method, path, data, place, repeat)
        parts = path.strip('/').split('/')
        if method == 'POST' and len(parts) == 7 and parts[4] == 'directs' and parts[6] == 'read' and self.team_phones:
            thread = data.get('thread')
            self._push_viewing(place.device, f'dm-{parts[5]}' + (f'-{thread}' if thread and thread != MAIN else ''))
        return answer

    def _push_viewing(self, device: str, chat: str) -> None:
        """A read mark comes from the chat on the screen, so the Mac knows that chat at once, before a read of updates
        names it: while the read of updates that runs now runs, else for VIEW_GAP seconds."""
        with self._push_wake:
            view = self._push_views.setdefault(device, [chat, time.time()])
            view[0] = chat
            if view[1] != math.inf:
                view[1] = time.time()

    def _phone_write(self, room, entry, writer, member, share, text, reply_to=None, thread=None, page=None) -> None:
        """A message of an agent into the chat of a phone member waits SETTLE seconds, then notifies. A question is a
        GitHub issue (docs/issues.md), so this Mac notifies no question. The caller holds the lock."""
        super()._phone_write(room, entry, writer, member, share, text, reply_to, thread, page)
        if writer != member:
            self._push_later(SETTLE, room, member, share, entry, None, 0)

    def _push_settings(self, member: str, data: dict | None = None) -> dict:
        """The notification settings of a member, the same on each of its phones (notification_settings.py), in the
        file `<data>/members/<member>/notifications.json` (SETTINGS_FILE). A missing file, a link, a file of more than
        16 KB and a file that is no JSON object give the defaults (arrangement.read). With `data`, PUT
        /v1/settings/notifications: change SETTINGS, write them as the file, whole, as layout.json is written
        (_phone_member_write), and answer them.

        The old path is the `settings` row `notifications:<member>`. Nothing reads it now: the one-time command
        `python3 -m coconut.notification_files` copies each row into a missing file."""
        from .arrangement import read
        path = self.root / 'members' / member / SETTINGS_FILE
        with self.lock:
            linked = any(folder.is_symlink() for folder in self._phone_member_folders(path))
            settings = normalized(None if linked else read(path)['arrangement'])
            if data is not None:
                settings = changed(settings, data, SETTINGS)
                self._phone_member_write(path, json.dumps({name: settings[name] for name in SETTINGS}).encode())
        return {name: settings[name] if name in SETTINGS else None for name in settings}

    def _push_register(self, device: str, data: dict) -> dict:
        """PUT /v1/device/push, with the checks and the answer of PushDelivery.registration. The work hours of the body
        (`schedule`, `outside_work_hours`) are kept for the device. The preferences are not: the settings of the member
        decide (_push_settings)."""
        token, environment, enabled = data.get('token'), data.get('environment'), data.get('enabled')
        route = data.get('relay')
        if environment == 'fcm':
            # FCM tokens are opaque and case sensitive. Only the relay can deliver to them.
            if (not isinstance(token, str) or not re.fullmatch(r'[!-~]{32,4096}', token)
                    or route is None or type(enabled) is not bool):
                raise ServiceError(400, 'Supply an FCM token, route and notification preference.')
        else:
            if (not isinstance(token, str) or not re.fullmatch(r'[0-9a-fA-F]{32,512}', token)
                    or len(token) % 2 or environment not in ('development', 'production') or type(enabled) is not bool):
                raise ServiceError(400, 'Supply an APNs token, environment, and notification preference.')
            token = token.lower()
        with self.transaction():
            schedule = registered(of_device(self.db, device), data)
            if schedule is not None:
                self.db.execute('INSERT INTO push_schedules VALUES (?,?) ON CONFLICT(device_id) DO UPDATE SET '
                                'data=excluded.data', (device, json.dumps(schedule)))
            if route is not None:
                if not validate_route(route) or not self._push_relay.configured:
                    phone = 'phone' if environment == 'fcm' else 'iPhone'
                    raise ServiceError(400, f'Register this {phone} with Coconuts notifications first.')
                self.db.execute('INSERT INTO push_routes VALUES (?,?) ON CONFLICT(device_id) DO UPDATE SET '
                                'data=excluded.data', (device, json.dumps(route)))
            elif self.db.execute('SELECT 1 FROM push_routes WHERE device_id=?', (device,)).fetchone():
                raise ServiceError(409, 'This iPhone uses encrypted notifications. Refresh its registration.')
            self.db.execute('DELETE FROM push_devices WHERE token=? AND environment=? AND device_id<>?',
                            (token, environment, device))
            self.db.execute('''INSERT INTO push_devices (device_id,token,environment,enabled,updated) VALUES
                (?,?,?,?,?) ON CONFLICT(device_id) DO UPDATE SET token=excluded.token,environment=excluded.environment,
                enabled=excluded.enabled,updated=excluded.updated''', (device, token, environment, int(enabled),
                                                                        time.time()))
        if not enabled:
            self._push_drop(device)
        elif schedule is not None:
            # The messages that wait for the work hours of this phone are decided again now, with the new work hours.
            with self._push_wake:
                # Only an item that waits for the work hours has no `kept` (len 8): a held chat (HELD) keeps its time.
                self._push_due = [(time.time(), *item[1:]) if item[6] == device and len(item) == 8 else item
                                  for item in self._push_due]
                heapq.heapify(self._push_due)
                self._push_wake.notify()
        if route is None:
            logging.getLogger(__name__).warning('Coconuts has no path to the phone %s (%s). Its notifications stop here.',
                                                device[:8], environment)
        return {'registered': True, 'configured': self._push_configured()}

    def _push_path(self, device: str) -> dict:
        """What this Mac can use to reach one phone: `route` (a relay route). `direct` is always false: a Mac no longer
        sends to Apple itself, and the field stays for the Exact app that reads it. `route` false means that no
        notification reaches the phone. An older app ignores both. A phone with no token has none of them."""
        with self.lock:
            row = self.db.execute('SELECT p.environment, r.device_id FROM push_devices p LEFT JOIN push_routes r '
                                  'ON r.device_id=p.device_id WHERE p.device_id=?', (device,)).fetchone()
        if not row:
            return {}
        return {'route': row[1] is not None and self._push_relay.configured, 'direct': False}

    def _push_configured(self) -> bool:
        return self._push_relay.configured

    def _push_drop(self, device: str) -> None:
        """Drop the waiting notifications of a phone whose notifications are off (PushDelivery.unregister_jobs), so a
        later registration gets none of them."""
        with self._push_wake:
            self._push_due = [item for item in self._push_due if item[6] != device]
            heapq.heapify(self._push_due)

    def _push_open(self, device: str, chat: str) -> bool:
        """True while the device shows the chat: its newest read of updates names it and runs, or ended less than
        VIEW_GAP seconds ago."""
        view = self._push_views.get(device)
        return bool(view) and view[0] == chat and time.time() - view[1] < VIEW_GAP

    def _push_later(self, delay, *item) -> None:
        with self._push_wake:
            self._push_number += 1
            heapq.heappush(self._push_due, (time.time() + delay, self._push_number, *item))
            self._push_wake.notify()

    def _push_run(self) -> None:
        # The due times are of the wall clock, as the openings of the work hours, and a wait is at most 1 second: after
        # a sleep of the Mac, an item that became due goes within that second.
        while not self.stopping.is_set():
            with self._push_wake:
                wait = self._push_due[0][0] - time.time() if self._push_due else 1
                if wait > 0:
                    # A chat that no read of a phone shows any more leaves the map (_push_open).
                    stale = time.time() - VIEW_GAP
                    self._push_views = {device: view for device, view in self._push_views.items() if view[1] > stale}
                    self._push_wake.wait(min(wait, 1))
                    continue
                item = heapq.heappop(self._push_due)[2:]
            try:
                self._push_send(*item)
            except Exception as error:
                # A failed notification never stops the service, and the log names no text.
                logging.getLogger(__name__).warning('Coconuts could not notify a phone: %s', type(error).__name__)

    def _push_badge(self, found: dict, member: str) -> int:
        """The badge of a member: the count of its unread chats. The caller holds the service lock."""
        return sum(1 for chat in self._phone_space(found, member)['bot_directs'] if chat['unread'])

    def _push_item(self, space: str, member: str, share: str, entry: str) -> dict | None:
        """What one message of an agent notifies the member of: the `alert`, the `thread` of the alerts of its chat,
        the `target` of the `coconut` part, the `chat` that the app opens, and the `badge`. None when nothing notifies:
        the member read the chat up to the message, the message is gone, or the agent is no longer shared with the space
        (_phone_share). The caller holds the service lock."""
        rows = self._phone_rows(space, member, share, 'AND d.entry=?', (entry,))
        found = self.team_store.room(space)
        if (not rows or found is None or found['state'] != ACTIVE or share not in self._phone_names(found)
                or rows[0]['first'] <= self._phone_read_position(space, member, share, rows[0]['thread'] or '')):
            return None
        chat = member, share
        # The conversation of the message, as push.direct_location names it and as the app names its chat.
        return {'alert': message_alert(rows[0], found['name']), 'thread': direct_thread(space, chat),
                'target': direct_target(space, chat), 'badge': self._push_badge(found, member),
                'chat': f'dm-t-{space}-{share}' + (f'-{rows[0]["thread"]}' if rows[0]['thread'] else '')}

    def _push_send(self, space, member, share, entry, device, tries, kept=None) -> None:
        """Notify each device of the member of one message of an agent, or the one device of a retry. A retry sends
        what the first try made (`kept`: the payload or the sealed envelope, and the expiry), because the relay
        refuses another request with the same notification ID."""
        if self.stopping.is_set() or not self._push_configured():
            return
        if kept == HELD:
            kept = None
        with self.lock:
            # The settings of the member (_push_settings) are read at each try, as notification_settings.notifies
            # reads them for a message of an agent.
            item = self._push_item(space, member, share, entry)
            if item is None or not notifies(self._push_settings(member), 'message'):
                return
            devices = self.db.execute('''SELECT p.device_id, p.token, p.environment, p.updated, r.data
                FROM push_devices p JOIN devices d ON d.id=p.device_id LEFT JOIN push_routes r ON r.device_id=p.device_id
                WHERE d.member=? AND p.enabled=1 AND p.device_id IS COALESCE(?, p.device_id)''',
                                      (member, device)).fetchall()
            schedules = {row[0]: of_device(self.db, row[0]) for row in devices}
        chat_id, current = item['chat'], time.time()
        for device_id, token, environment, updated, route in devices:
            schedule = schedules[device_id]
            if not route or not self._push_relay.configured:
                # No path to this phone, and a retry cannot make one. The app reads that from /v1/push/config.
                continue
            if device is None and self._push_open(device_id, chat_id):
                # This phone shows the chat: its notification waits until HOLD seconds after the message, and is decided
                # again then, with the read position of the member.
                self._push_later(HOLD - SETTLE, space, member, share, entry, device_id, tries, HELD)
                continue
            if kept is None and schedule['enabled'] and not in_window(schedule, current):
                # Outside the work hours of this phone, an item that did not reach the relay waits for their next
                # opening and is decided again then.
                self._push_later(next_opening(schedule, current) - current, space, member, share, entry, device_id,
                                 tries)
                continue
            notification = str(uuid5(NAMESPACE_URL, f'{device_id}:item:direct:{space}:{entry}'))
            collapse = hashlib.sha256(entry.encode()).hexdigest()
            route = json.loads(route)
            sent = kept
            if sent is None:
                payload = {'aps': {'alert': item['alert'], 'sound': 'default', 'thread-id': item['thread']},
                           'coconut': {'version': 1, 'device_id': device_id, 'kind': 'direct',
                                       'direct': item['target']},
                           # The conversation of the message, as push.direct_location names it.
                           'navigate': chat_location(chat_id) + '&device=' + quote(device_id, safe='')}
                sent = {'payload': payload, 'expires': time.time() + LIFETIME}
            if 'envelope' not in sent:
                sent['payload']['aps']['badge'] = item['badge']
                try:
                    sent = {'envelope': self._push_relay.seal(route['public_key'], sent['payload'], notification,
                                                              sent['expires']), 'expires': sent['expires']}
                except Exception:
                    # The helper failed for this phone only: try it again later, and go on with the others.
                    if tries + 1 < TRIES:
                        self._push_later(30 * 2 ** tries, space, member, share, entry, device_id, tries + 1)
                    continue
            status, reason = self._push_relay.send(route, sent['envelope'], notification, collapse, sent['expires'])
            if status == 410 or (status == 400 and reason in ('BadDeviceToken', 'DeviceTokenNotForTopic')) or (
                    route and status == 401):
                # The provider or relay no longer knows the phone. A registration that changed meanwhile stays.
                with self.transaction():
                    if self.db.execute('DELETE FROM push_devices WHERE device_id=? AND updated=?',
                                       (device_id, updated)).rowcount:
                        self.db.execute('DELETE FROM push_routes WHERE device_id=?', (device_id,))
            elif status in (0, 403, 429, 500, 503) and tries + 1 < TRIES:
                self._push_later(30 * 2 ** tries, space, member, share, entry, device_id, tries + 1, sent)
