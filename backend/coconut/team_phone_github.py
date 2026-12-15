"""Notices of the GitHub inbox for the phones of the members (docs/issues.md, "Notices on the phone").

The phone reads GitHub only while the app is open, so this Mac watches the inbox for it. A phone that is signed in to
GitHub hands its token to the Mac with `PUT /v1/device/github` (`token`, `login`), through the tunnel, which seals each
request end to end. The Mac keeps it in one file of the phone, `<data>/github/<device>.json` (mode 0600, the folder
0700), and in no table, log or answer. `DELETE /v1/device/github` forgets it: the phone sends it at Sign out. The file
of a phone that this Mac no longer knows (a removed phone or member) goes at the next read, and an answer 401 of GitHub
forgets the token too.

Each POLL seconds the Mac asks the search of GitHub, as the person, the two asks of the inbox of the phone (ASKS, the
same as INBOX_ASKS of exact/app.ts). An item that the last answer did not have notifies that phone once: "Assigned to
you" or "Review requested", with the repository, the number and the title. A tap opens the page of the item in the app
(`/issue/<key>`). The first answer after a hand-off only learns what is there. An item stays unseen while it is outside
the work hours of the phone (push_schedule.py) or while its notice did not reach the relay, so it notifies at a later
read while it is still in the inbox. After a rate limit the Mac asks nothing until GitHub allows it again.

The notices go the same sealed relay route as the notices of a chat (team_phone_push.py). A phone with no route gets
none.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from .push_relay import notification_text
from .push_schedule import in_window, of_device
from .service_base import ServiceError

API = 'https://api.github.com'
# The inbox of the phone (exact/app.ts, INBOX_ASKS): assigned to the person, and the pull requests that wait on their
# review. The kind of each ask names its notice.
ASKS = (('assigned', 'is:open assignee:@me archived:false'),
        ('review', 'is:open is:pr review-requested:@me archived:false'))
TITLES = {'assigned': 'Assigned to you', 'review': 'Review requested'}
POLL = 60
FOLDER = 'github'
# A notice that the relay did not take is tried again at the next read, TRIES times at most.
TRIES = 5
LIFETIME = 86400
# The items that a file keeps as seen when GitHub had more than one page of them.
SEEN = 1000
DEVICE = re.compile(r'[A-Za-z0-9_-]{1,128}')
LOGIN = re.compile(r'[A-Za-z0-9-]{0,39}')
log = logging.getLogger(__name__)


class GithubRefused(Exception):
    """GitHub took the token no longer (401)."""


class GithubPaused(Exception):
    """A rate limit: `until` is the time of the next allowance."""

    def __init__(self, until: float):
        super().__init__()
        self.until = until


def item_key(repo: str, number: int) -> str:
    """The name of an item in a route of the app (exact/app.ts, issueKey): `<owner>/<name>#<n>` without `/` and `#`."""
    return f'{repo}#{number}'.replace('/', '--').replace('#', '--')


def search(token: str, ask: str) -> tuple[list[dict], bool]:
    """One search of GitHub as the person: the items (`id` `<owner>/<name>#<n>`, `repo`, `number`, `title`) and whether
    GitHub had more than one page of them."""
    request = Request(f'{API}/search/issues?' + urlencode({'q': ask, 'sort': 'updated', 'per_page': 100}), headers={
        'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'Coconuts'})
    try:
        with urlopen(request, timeout=20) as reply:
            data = json.loads(reply.read(4_000_000))
    except HTTPError as error:
        if error.code == 401:
            raise GithubRefused() from None
        headers = error.headers
        after = float(headers.get('retry-after') or 0)
        if error.code == 429 or (error.code == 403 and (after or headers.get('x-ratelimit-remaining') == '0')):
            reset = float(headers.get('x-ratelimit-reset') or 0)
            raise GithubPaused(max(time.time() + max(after, POLL), reset)) from None
        raise
    items = []
    for row in data.get('items') or []:
        repo = str(row.get('repository_url') or '').rsplit('/repos/', 1)[-1]
        number = row.get('number')
        if repo.count('/') == 1 and type(number) is int:
            items.append({'id': f'{repo}#{number}', 'repo': repo, 'number': number,
                          'title': str(row.get('title') or '')})
    return items, int(data.get('total_count') or 0) > len(items)


class TeamPhoneGithub:
    """The GitHub notices of the phones. Service has this class before TeamPhonePush, whose relay it uses."""

    def _init_team_phones(self, phones: bool) -> None:
        super()._init_team_phones(phones)
        if not phones:
            return
        self._github_lock = threading.RLock()
        # The time before which GitHub wants no read with the token of a device (a rate limit), in memory only.
        self._github_paused: dict[str, float] = {}
        self._github_wake = threading.Event()
        threading.Thread(target=self._github_run, name='coconut-github-notices', daemon=True).start()

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        if path == '/v1/device/github' and method in ('PUT', 'DELETE', 'GET') and self.team_phones:
            device = getattr(place, 'device', '')
            if not DEVICE.fullmatch(device or ''):
                raise ServiceError(400, 'This phone has no device ID.')
            if method == 'PUT':
                return self._github_hand(device, data)
            if method == 'DELETE':
                self._github_forget(device)
            return {'watching': self._github_file(device).is_file()}
        return super().phone_request(method, path, data, place, repeat)

    def _github_folder(self) -> Path:
        return self.root / FOLDER

    def _github_file(self, device: str) -> Path:
        return self._github_folder() / f'{device}.json'

    def _github_hand(self, device: str, data: dict) -> dict:
        """PUT /v1/device/github: keep the token and the login of this phone. A new token or login starts again with
        a first read that only learns the inbox; the same one keeps what the Mac saw."""
        token, login = data.get('token'), data.get('login')
        if not isinstance(token, str) or not re.fullmatch(r'[!-~]{20,255}', token):
            raise ServiceError(400, 'Supply the GitHub token of this phone.')
        if not isinstance(login, str) or not LOGIN.fullmatch(login):
            raise ServiceError(400, 'Supply the GitHub login of this phone.')
        with self._github_lock:
            kept = self._github_read(device)
            if not kept or kept.get('token') != token or kept.get('login') != login:
                self._github_write(device, {'token': token, 'login': login, 'seen': None, 'pending': {}})
        self._github_wake.set()
        return {'watching': True}

    def _github_forget(self, device: str) -> None:
        with self._github_lock:
            self._github_file(device).unlink(missing_ok=True)
            self._github_paused.pop(device, None)

    def _github_read(self, device: str) -> dict | None:
        path = self._github_file(device)
        try:
            if path.is_symlink() or path.stat().st_size > 2_000_000:
                return None
            kept = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
        return kept if isinstance(kept, dict) and isinstance(kept.get('token'), str) else None

    def _github_write(self, device: str, kept: dict) -> None:
        """Write the file of a phone whole, readable only by this user, through a new file and a rename."""
        folder = self._github_folder()
        if folder.is_symlink():
            raise ServiceError(500, 'The GitHub folder of this Mac is a link.')
        folder.mkdir(mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        path = self._github_file(device)
        temporary = folder / f'.{device}.{uuid4().hex}'
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'w') as file:
            json.dump(kept, file)
        os.replace(temporary, path)

    def _github_devices(self) -> list[str]:
        """The phones that handed a token. The file of a phone that this Mac no longer knows goes."""
        folder = self._github_folder()
        if folder.is_symlink() or not folder.is_dir():
            return []
        named = [path.stem for path in folder.glob('*.json') if DEVICE.fullmatch(path.stem)]
        with self.lock:
            known = {row[0] for row in self.db.execute('SELECT id FROM devices')}
        for device in named:
            if device not in known:
                self._github_forget(device)
        return [device for device in named if device in known]

    def _github_run(self) -> None:
        while not self.stopping.is_set():
            self._github_wake.clear()
            try:
                for device in self._github_devices():
                    if self.stopping.is_set():
                        return
                    try:
                        self._github_watch(device)
                    except Exception as error:
                        # One phone never stops the others, and the log names no token and no text.
                        log.warning('Coconuts could not read GitHub for a phone: %s', type(error).__name__)
            except Exception as error:
                log.warning('Coconuts could not read GitHub for the phones: %s', type(error).__name__)
            self._github_wake.wait(POLL)

    def _github_watch(self, device: str) -> None:
        """One read of the inbox of one phone, and its notices."""
        if self._github_paused.get(device, 0) > time.time():
            return
        with self._github_lock:
            kept = self._github_read(device)
        if not kept:
            return
        token = kept['token']
        found: dict[str, dict] = {}
        more = False
        try:
            for kind, ask in ASKS:
                items, cut = search(token, ask)
                more = more or cut
                for item in items:
                    # An item assigned to the person is "Assigned to you", also when it asks for their review.
                    found.setdefault(item['id'], {**item, 'kind': kind})
        except GithubRefused:
            with self._github_lock:
                if (self._github_read(device) or {}).get('token') == token:
                    self._github_forget(device)
            return
        except GithubPaused as pause:
            self._github_paused[device] = pause.until
            return
        names = {f'{item["kind"]} {item["id"]}': item for item in found.values()}
        seen = kept.get('seen')
        pending = kept.get('pending') or {}
        if seen is None:
            # The first read after a hand-off: what is in the inbox now is no news.
            seen = list(names)
        else:
            schedule = self._github_schedule(device)
            for name, item in names.items():
                if name in seen or name in pending:
                    continue
                if schedule['enabled'] and not in_window(schedule, time.time()):
                    continue
                pending[name] = {'item': item, 'tries': 0, 'id': str(uuid4()), 'expires': time.time() + LIFETIME}
            # An item that left the inbox notifies again when it comes back, unless GitHub had more than one page.
            seen = [name for name in seen if name in names or more][-SEEN:]
            for name in list(pending):
                if name not in names:
                    del pending[name]
                    continue
                if self._github_notify(device, pending[name]):
                    del pending[name]
                    seen.append(name)
                elif pending[name]['tries'] >= TRIES:
                    del pending[name]
                    seen.append(name)
        with self._github_lock:
            # A hand-off or a sign-out during the read wins.
            if (self._github_read(device) or {}).get('token') == token:
                self._github_write(device, {**kept, 'seen': seen, 'pending': pending})

    def _github_schedule(self, device: str) -> dict:
        with self.lock:
            return of_device(self.db, device)

    def _github_notify(self, device: str, notice: dict) -> bool:
        """Send one notice to the phone through its relay route. True when it is done with: the relay took it, or the
        phone has no route to try again with."""
        if notice['expires'] - POLL < time.time():
            # The relay takes no notice that ends within a minute: this one is old news.
            return True
        if not self._push_configured():
            return False
        with self.lock:
            row = self.db.execute('SELECT r.data FROM push_devices p JOIN push_routes r ON r.device_id=p.device_id '
                                  'WHERE p.device_id=? AND p.enabled=1', (device,)).fetchone()
        if not row:
            # Notifications are off on this phone, or it has no route: nothing to send, and nothing waits.
            return True
        item = notice['item']
        notice['tries'] += 1
        route = json.loads(row[0])
        payload = {'aps': {'alert': {'title': TITLES[item['kind']],
                                     'body': notification_text(f'{item["repo"]}#{item["number"]} {item["title"]}')},
                           'sound': 'default', 'thread-id': 'github'},
                   'coconut': {'version': 1, 'device_id': device, 'kind': 'github'},
                   'navigate': f'/issue/{quote(item_key(item["repo"], item["number"]), safe="")}?'
                               + urlencode({'from': 'push', 'device': device})}
        try:
            envelope = self._push_relay.seal(route['public_key'], payload, notice['id'], notice['expires'])
        except Exception:
            return False
        # A second request with the same ID gets the answer of the first from the relay (relay/src/device.js), so a
        # notice that went but whose answer was lost goes once.
        collapse = hashlib.sha256(f'{device}:github:{item["id"]}'.encode()).hexdigest()
        status, reason = self._push_relay.send(route, envelope, notice['id'], collapse, notice['expires'])
        return status in (200, 410) or (status == 400 and reason in ('BadDeviceToken', 'DeviceTokenNotForTopic'))
