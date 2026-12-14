#!/usr/bin/env python3
"""The desk of the review Mac: it gives each App Review person a pairing link (docs/review-instance.md).

  review_desk.py run    --data <folder>   Serve the requests of the review desk of the relay, until stopped.
  review_desk.py once   --data <folder>   One pass: the pages, the removals, and one short poll.
  review_desk.py pages  --data <folder>   Save the sample pages now.
  review_desk.py prune  --data <folder>   Remove the old members now.
  review_desk.py token  --data <folder>   Make the host token in <folder>/host-token, and print its SHA-256.
  review_desk.py hash                     Ask for the review password, and print its SHA-256.

The review Mac has no open port. So the desk asks the relay for work (relay/src/review.js): a long poll gives it the
requests of the people, and it answers each one with a link of `coconut pair-link <member> <space> --json`. Each link
makes a new member with a private chat. The desk then writes the first messages of the agent into that chat, removes
members that nobody used for some time, and saves the sample pages again once a day.

The folder has three files. `desk.json` has the settings (SETTINGS below; `space` and `agent_home` are required).
`host-token` has the token for the relay, with mode 0600. The desk writes `state.json`. The script uses only the
standard library. It prints no link and no token.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import argparse
import getpass
import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request

import company as companies

ROOT = Path(__file__).resolve().parents[1]


def default_broker() -> str | None:
    """The relay of the company file of this folder (docs/company.md), or None for the example company, whose relay
    does not exist: desk.json must then name the broker."""
    company = companies.installed()
    return None if companies.made_up(company) else companies.values(company)['relay_url']


# The settings of desk.json and their defaults. None means that the file must name it.
SETTINGS = {
    # The relay with the review desk. Without it in the file: the relay of the company file (default_broker).
    'broker': None,
    # The `coconut` tool, and the install folder of the review service (COCONUT_INSTALL_DIR).
    'coconut': '/Applications/Coconut.app/Contents/Helpers/coconut',
    'install': '~/Coconut',
    # The name of the review space, and the folder of its agent.
    'space': None,
    'agent_home': None,
    # A new member is "<member_prefix> <date> <number>". The desk removes only members with this prefix.
    'member_prefix': 'Reviewer',
    # A member goes after this many hours without a message, and a member that never paired after these minutes.
    'expire_hours': 48,
    'unpaired_minutes': 60,
    # The most members at one time. The relay sidecar of a Mac keeps 31 phones (team_phone_admin.RELAY_PHONES).
    'max_members': 20,
    # The hour of the day, in UTC, of the removals. Each removal of a paired member restarts the relay sidecar.
    'quiet_hour': 10,
    # The sample pages: the folder, and the key, the title and the file of each page. The keys are the ones that the
    # tabs of the app look up (docs/exact.md, "What is in it").
    'pages': str(ROOT / 'review' / 'pages'),
    'page_list': [
        {'key': 'grow', 'title': 'Finance', 'file': 'grow.html'},
        {'key': 'ship', 'title': 'Product', 'file': 'ship.html'},
        {'key': 'support', 'title': 'Support', 'file': 'support.html'},
    ],
    # The first messages of the agent in the chat of a new member.
    'seed': [
        'Hello. I am the demo agent of Coconuts. I run on a Mac of the Coconuts team that is set up for App Review.',
        'I am a real AI model. I have no tools, and I read only what you write in this chat. Send me a message, and I '
        'answer in a few seconds.',
        'To see a notification: send me a message, then lock the iPhone.',
    ],
}
POLL_SECONDS = 25
USER_AGENT = 'coconut-review-desk'


def say(text: str) -> None:
    print(f'{datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")} {text}', flush=True)


def instant(text) -> float | None:
    """The Unix time of a time of the store, such as 2026-12-10T09:00:00.123456Z."""
    try:
        return datetime.fromisoformat(str(text).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def read_private(path: Path) -> str:
    """The text of a file that only this account reads."""
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise SystemExit(f'{path} must be a file with mode 0600, and no link.')
    return path.read_text().strip()


class Desk:
    def __init__(self, data: Path, clock=time.time):
        self.data = data.expanduser().resolve()
        self.clock = clock
        try:
            given = json.loads((self.data / 'desk.json').read_text())
        except (OSError, ValueError) as error:
            raise SystemExit(f'The desk could not read {self.data / "desk.json"}: {error}') from None
        unknown = sorted(set(given) - set(SETTINGS)) if isinstance(given, dict) else ['(no JSON object)']
        if unknown:
            raise SystemExit(f'desk.json has settings that the desk does not know: {", ".join(unknown)}.')
        self.settings = {**SETTINGS, **given}
        if not self.settings['broker']:
            self.settings['broker'] = default_broker()
        missing = sorted(name for name, value in self.settings.items() if value in (None, ''))
        if missing:
            raise SystemExit(f'desk.json must name: {", ".join(missing)}.')
        self.install = Path(self.settings['install']).expanduser()
        self.store = self.install / '.runtime' / 'host'
        self.home = Path(self.settings['agent_home']).expanduser()
        self.state_file = self.data / 'state.json'
        try:
            self.state = json.loads(self.state_file.read_text())
        except (OSError, ValueError):
            self.state = {}

    # The state: the day and the count of the names, the members with their first messages, and the days of the last
    # pages and removals.

    def save(self) -> None:
        part = self.state_file.with_name('.state.json.new')
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), 'w') as stream:
            json.dump(self.state, stream)
        os.replace(part, self.state_file)

    def day(self) -> str:
        return datetime.fromtimestamp(self.clock(), timezone.utc).strftime('%Y-%m-%d')

    # The `coconut` tool and the service of the review install.

    def coconut(self, *words: str) -> subprocess.CompletedProcess:
        environment = dict(os.environ, COCONUT_INSTALL_DIR=str(self.install))
        return subprocess.run([self.settings['coconut'], *words], env=environment, capture_output=True, text=True,
                              timeout=180, check=False)

    def members(self) -> list[dict]:
        """The members that the desk made, oldest first: the phone members of the space with the prefix of the desk."""
        result = self.coconut('phones', '--json')
        if result.returncode:
            raise RuntimeError(f'coconut phones failed: {result.stderr.strip()[-300:]}')
        prefix = self.settings['member_prefix'] + ' '
        return [member for member in json.loads(result.stdout)['members']
                if member.get('team') == self.settings['space'] and str(member.get('name', '')).startswith(prefix)]

    def service(self, method: str, path: str, body: dict | None = None) -> dict:
        """One request to the service of the review install, with the token of its bridge file."""
        bridge = json.loads(read_private(self.store / 'gateway' / 'bridge.json'))
        request = urllib.request.Request(bridge['url'] + path, method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={'Authorization': 'Bearer ' + bridge['token'],
                                                  'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read() or b'{}')

    # A link for one person.

    def mint(self) -> str:
        """Make a new member and return its pairing link. At the limit, the member that was unused the longest goes
        first."""
        members = self.members()
        if len(members) >= int(self.settings['max_members']):
            self.remove(sorted(members, key=self.last_used)[:len(members) - int(self.settings['max_members']) + 1],
                        'the desk is full')
        day = self.day()
        if self.state.get('day') != day:
            self.state.update(day=day, count=0)
        for _ in range(5):
            self.state['count'] = int(self.state.get('count', 0)) + 1
            self.save()
            name = f"{self.settings['member_prefix']} {day} {self.state['count']}"
            result = self.coconut('pair-link', name, self.settings['space'], '--json')
            if result.returncode == 0:
                break
            # A member of an earlier state file has this name: the next number is free.
            if 'has the name' not in result.stderr:
                raise RuntimeError(f'coconut pair-link failed: {result.stderr.strip()[-300:]}')
        else:
            raise RuntimeError('coconut pair-link found no free name.')
        made = json.loads(result.stdout)
        # The tool also writes a picture of the link for a person at the Mac. Nobody is at this Mac.
        picture = Path(made.get('png') or '')
        if picture.name.startswith('coconut-pair-') and picture.suffix == '.png':
            picture.unlink(missing_ok=True)
        say(f'Made a link for {name}.')
        return made['link']

    # The first messages of the agent.

    def seed(self) -> None:
        """Write the first messages of the agent into the chat of each member that has none yet. It is a send outside
        a turn (docs/team-log.md, "A send outside a turn"): the same message ID a second time writes nothing."""
        seeded = self.state.setdefault('seeded', [])
        members = self.members()
        waiting = [member for member in members if member['member'] not in seeded]
        if waiting:
            home = os.path.realpath(self.home)
            agent = next((bot for bot in self.service('GET', '/v1/team/bots').get('bots', [])
                          if os.path.realpath(bot.get('home') or '') == home), None)
            if agent is None:
                raise RuntimeError(f'The service has no agent for the folder {self.home}.')
        for member in waiting:
            chat = f"{agent['id']}:team:{member['room']}:direct:{member['member']}"
            for number, text in enumerate(self.settings['seed']):
                answer = self.service('POST', '/v1/gateway/messages', {
                    'home': home, 'chat_id': chat, 'kind': 'send', 'text': text,
                    'message_id': f"review-seed-{member['member'][:16]}-{number}"})
                if answer.get('recorded') is False:
                    raise RuntimeError(f"The chat of {member['name']} did not take a first message: "
                                       f"{answer.get('reason')}")
            seeded.append(member['member'])
            say(f"Wrote the first messages for {member['name']}.")
        # A member that is gone needs no mark.
        self.state['seeded'] = [member for member in seeded if member in {item['member'] for item in members}]
        self.save()

    # The removals.

    def last_used(self, member: dict) -> float:
        """When the member last did something: its start, the pairing of a phone, or the newest message of its chat.
        The store is read only, and a store that does not read leaves the two times of `coconut phones`."""
        times = [member.get('created_at')] + [phone.get('paired_at') for phone in member.get('phones', [])]
        try:
            with sqlite3.connect(f"file:{self.store / 'coconut.sqlite3'}?mode=ro", uri=True, timeout=5) as db:
                times.append(db.execute('SELECT MAX(updated_at) FROM team_directs WHERE room=? AND member=?',
                                        (member['room'], member['member'])).fetchone()[0])
        except sqlite3.Error:
            pass
        return max([found for found in map(instant, times) if found is not None], default=0.0)

    def remove(self, members: list[dict], why: str) -> None:
        for member in members:
            result = self.coconut('phones', 'remove', member['member'], '--json')
            if result.returncode:
                say(f"coconut phones remove failed for {member['name']}: {result.stderr.strip()[-300:]}")
            else:
                say(f"Removed {member['name']}: {why}.")

    def prune(self, paired: bool) -> None:
        """Remove the members that never paired in time. With `paired`, also the members that nobody used for
        `expire_hours`: each such removal restarts the relay sidecar, so they go in one batch."""
        now = self.clock()
        never, old = [], []
        for member in self.members():
            age = now - self.last_used(member)
            if not member.get('phones'):
                if age > float(self.settings['unpaired_minutes']) * 60:
                    never.append(member)
            elif paired and age > float(self.settings['expire_hours']) * 3600:
                old.append(member)
        self.remove(never, 'no phone paired')
        self.remove(old, f"unused for {self.settings['expire_hours']} hours")

    # The sample pages.

    def pages(self) -> None:
        folder = Path(self.settings['pages']).expanduser()
        for page in self.settings['page_list']:
            result = self.coconut('page', 'save', '--home', str(self.home), '--key', page['key'], '--title',
                                  page['title'], '--format', page.get('format', 'html'), '--audience', 'team',
                                  '--file', str(folder / page['file']))
            if result.returncode:
                raise RuntimeError(f"coconut page save failed for {page['key']}: "
                                   f"{(result.stderr or result.stdout).strip()[-300:]}")
        say(f"Saved {len(self.settings['page_list'])} pages.")

    # The relay.

    def relay(self, method: str, path: str, body: dict | None = None, timeout: float = 30) -> tuple[int, dict]:
        token = read_private(self.data / 'host-token')
        request = urllib.request.Request(self.settings['broker'].rstrip('/') + path, method=method,
                                         data=None if body is None else json.dumps(body).encode(),
                                         headers={'Authorization': 'Bearer ' + token, 'User-Agent': USER_AGENT,
                                                  'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                text = response.read()
                return response.status, (json.loads(text) if text else {})
        except urllib.error.HTTPError as error:
            error.close()
            return error.code, {}

    def serve(self, wait: int = POLL_SECONDS) -> int:
        """One long poll, and the answer of each request that it gives. Return the count of the requests."""
        status, answer = self.relay('GET', f'/v1/review/requests?wait={wait}', timeout=wait + 15)
        if status == 204:
            return 0
        if status != 200:
            raise RuntimeError({401: 'The relay refused the host token.', 503: 'The review desk of the relay is off.'}
                               .get(status, f'The relay answered {status}.'))
        requests = answer.get('requests') or []
        for request in requests:
            try:
                body = {'link': self.mint()}
            except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                say(f'No link: {error}')
                body = {'error': True}
            status, _ = self.relay('POST', f"/v1/review/requests/{request['id']}", body)
            if status != 204:
                say(f'The relay did not take the answer ({status}): the person no longer waits.')
        return len(requests)

    def chores(self, force: bool = False) -> None:
        """The work beside the links. A step that fails says so and runs again at the next pass."""
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        steps = [('seed', self.seed, True), ('prune', lambda: self.prune(False), True)]
        if force or self.state.get('pages') != self.day():
            steps.append(('pages', self.pages, False))
        if force or (self.state.get('pruned') != self.day() and now.hour == int(self.settings['quiet_hour'])):
            steps.append(('pruned', lambda: self.prune(True), False))
        for name, step, each_pass in steps:
            try:
                step()
            except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
                say(f'{name}: {error}')
                continue
            if not each_pass:
                self.state[name] = self.day()
                self.save()

    def run(self) -> None:
        say(f"The desk serves the company {self.settings['space']} through {self.settings['broker']}.")
        pause, chores_at = 5, 0.0
        while True:
            if self.clock() - chores_at >= 60:
                self.chores()
                chores_at = self.clock()
            try:
                if self.serve():
                    # The first messages come right after the link, before the phone shows the chat.
                    self.chores()
                pause = 5
            except (RuntimeError, OSError, ValueError, KeyError) as error:
                # A relay or a network that is down: wait longer each time, up to a minute.
                say(f'{error} The desk tries again in {pause} seconds.')
                time.sleep(pause)
                pause = min(60, pause * 2)


def make_token(data: Path) -> None:
    data = data.expanduser()
    data.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = data / 'host-token'
    if path.exists() or path.is_symlink():
        token = read_private(path)
    else:
        token = secrets.token_hex(32)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), 'w') as stream:
            stream.write(token + '\n')
    print(hashlib.sha256(token.encode()).hexdigest())


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=['run', 'once', 'pages', 'prune', 'token', 'hash'])
    parser.add_argument('--data', type=Path, help='The folder with desk.json and host-token.')
    args = parser.parse_args()
    if args.action == 'hash':
        # A terminal does not show the password. The relay compares it as the page sends it: without the spaces
        # around it.
        password = getpass.getpass('Review password: ') if sys.stdin.isatty() else sys.stdin.readline()
        if not password.strip():
            parser.error('The password is empty.')
        print(hashlib.sha256(password.strip().encode()).hexdigest())
        return
    if args.data is None:
        parser.error(f'{args.action} needs --data.')
    if args.action == 'token':
        make_token(args.data)
        return
    desk = Desk(args.data)
    if args.action == 'run':
        desk.run()
    elif args.action == 'pages':
        desk.pages()
    elif args.action == 'prune':
        desk.prune(True)
    else:
        desk.chores(force=True)
        desk.serve(wait=1)


if __name__ == '__main__':
    main()
