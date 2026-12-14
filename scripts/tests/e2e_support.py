"""One scratch Coconuts service for the end to end tests (scripts/tests/test_e2e_*.py).

A test of this kind runs the real service process and talks to it as its three clients do:

- the operator and the agent, with the token of `<data>/gateway/bridge.json`: `mac()` sends the route that the
  `coconuts` command sends, and `tool()` runs the built command itself (a Mac with `swift build` only);
- the phone of a member, on the listener of the tunnel with the key and the token of a paired phone: `Phone`;
- the harness, on the gateway routes: `Scratch.answer()` takes a turn and ends it, with no model.

What stands in for the world outside the Mac:

- the relay of the company log is a small server in the test process (`Relay`), on 127.0.0.1;
- the helper of the company log is scripts/tests/e2e_team_helper.py, or the real one of COCONUT_E2E_TEAM_HELPER;
- the tunnel sidecar is absent: the test is the sidecar, so it names the key of the phone in `X-Coconut-Peer`.

Nothing here reads or writes outside one temporary folder, which is also HOME for each process that it starts. The
service never starts on a folder outside the temporary folder of the system (`safe_folder`), and it always stops.
"""
from __future__ import annotations

import atexit
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / 'backend'
STAND_IN_HELPER = Path(__file__).with_name('e2e_team_helper.py')
# The real helper, built by `python3 scripts/team.py build` or by Coconut.app. Without it, the stand-in.
HELPER_VARIABLE = 'COCONUT_E2E_TEAM_HELPER'
# The built `coconuts` command. Without it, mac/.build/debug/CoconutTool when `swift build` made it.
TOOL_VARIABLE = 'COCONUT_E2E_TOOL'
# A CI job that built the command sets this, so that a missing command fails the job and does not skip its tests.
NEED_TOOL_VARIABLE = 'COCONUT_E2E_NEED_TOOL'
START_SECONDS = 30
PORT_TRIES = 3
STOP_SECONDS = 20
WAIT_SECONDS = 20


def tool_path() -> Path | None:
    """The built `coconuts` command, or None on a machine that did not build it (a Linux runner)."""
    named = os.environ.get(TOOL_VARIABLE)
    path = Path(named) if named else ROOT / 'mac/.build/debug/CoconutTool'
    return path if path.is_file() and os.access(path, os.X_OK) else None


def need_tool(test_class):
    """Skip the tests of a class on a machine without the built command, unless the job says that it built one."""
    if tool_path() is None and os.environ.get(NEED_TOOL_VARIABLE) != '1':
        return unittest.skip('The coconuts command is not built here: cd mac && swift build --product CoconutTool.')(
            test_class)
    return test_class


def safe_folder(path) -> Path:
    """The folder, when it is inside the temporary folder of the system. A test never runs a service elsewhere: a
    wrong path could be the data of a real Mac."""
    folder, base = Path(os.path.realpath(path)), Path(os.path.realpath(tempfile.gettempdir()))
    if folder == base or base not in folder.parents:
        raise RuntimeError(f'An end to end test runs only in a folder inside {base}, not in {folder}.')
    return folder


def spare_port() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        return probe.getsockname()[1]


class Refused(Exception):
    """The service answered with an error status. `status` is the status and `body` the JSON of the answer."""

    def __init__(self, status: int, body):
        super().__init__(f'{status}: {body}')
        self.status, self.body = status, body


def request(port: int, method: str, path: str, body=None, headers=None, timeout: float = 30):
    """One request to a listener of the scratch service. Return the JSON of the answer, or its text for a page."""
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)
    try:
        data = None if body is None else json.dumps(body).encode()
        headers = dict(headers or {}, **({'Content-Type': 'application/json'} if data is not None else {}))
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        content = response.read()
    finally:
        connection.close()
    if response.getheader('Content-Type', '').startswith('application/json'):
        value = json.loads(content)
    else:
        value = content.decode()
    if response.status >= 400:
        raise Refused(response.status, value)
    return value


class Relay:
    """A stand-in for the relay of the company log: it keeps the entries of each company in memory and gives them back.
    It checks no proof and no token. Each other route answers 204, as the relay does for a ticket or a leave."""

    def __init__(self):
        relay = self
        self.rooms: dict[str, dict] = {}
        self.lock = threading.Lock()

        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, format, *args):
                pass

            def answer(self, status, value=None):
                content = b'' if value is None else json.dumps(value).encode()
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def serve(self):
                length = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                path, _, query = self.path.partition('?')
                parts = path.strip('/').split('/')[2:]
                with relay.lock:
                    self.answer(*relay.route(self.command, parts, query, body))

            do_GET = do_POST = do_PUT = do_DELETE = serve

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .1}, daemon=True).start()

    def route(self, method: str, parts: list[str], query: str, body: dict) -> tuple:
        if len(parts) == 1 and method == 'PUT':
            self.rooms.setdefault(parts[0], {'admin': body.get('member'), 'entries': {}, 'seq': 0})
            return 201, {}
        room = self.rooms.get(parts[0]) if parts else None
        if room is None:
            return 404, {'error': 'not_found'}
        if parts[1:] == ['entries'] and method == 'POST':
            room['seq'] += 1
            first = room['entries'].get(body['id'], {}).get('first', room['seq'])
            room['entries'][body['id']] = {'id': body['id'], 'member': room['admin'], 'kept': bool(body['kept']),
                                           'body': body['body'], 'seq': room['seq'], 'first': first,
                                           'at': int(time.time() * 1000)}
            return 200, {'seq': room['seq'], 'first': first}
        if parts[1:] == ['entries'] and method == 'GET':
            after = int(query.partition('after=')[2] or 0)
            entries = sorted((entry for entry in room['entries'].values() if entry['seq'] > after),
                             key=lambda entry: entry['seq'])
            return 200, {'entries': entries, 'last': room['seq']}
        if parts[1:] == ['members'] and method == 'GET':
            return 200, {'members': [{'member': room['admin'], 'admin': True, 'joined': 0}]}
        return 204, None

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Phone:
    """The phone of one member: the key of the phone, as the tunnel sidecar names it, and the token of its pairing."""

    def __init__(self, scratch: 'Scratch', name: str, peer: str, token: str):
        self.scratch, self.name, self.peer, self.token = scratch, name, peer, token
        self.member = ''

    def send(self, method: str, path: str, body=None, key: str | None = None):
        headers = {'X-Coconut-Peer': self.peer, 'Authorization': f'Bearer {self.token}'}
        if method != 'GET':
            # The app sends a new key with each write, and the service refuses a write without one.
            headers['Idempotency-Key'] = key or str(uuid.uuid4())
        return request(self.scratch.tunnel_port, method, path, body, headers)

    def get(self, path: str):
        return self.send('GET', path)

    def status(self, method: str, path: str, body=None) -> int:
        """The status of an answer: 200, or the status of the refusal."""
        try:
            self.send(method, path, body)
        except Refused as refused:
            return refused.status
        return 200


class Scratch:
    """A scratch service with the phones on and no runner, in a new temporary folder."""

    # In a company file of a test: the address of the stand-in relay of this service, which it has only once it runs.
    STAND_IN = 'the stand-in relay'

    def __init__(self, company: dict | None = None):
        self.base = safe_folder(tempfile.mkdtemp(prefix='coconuts-e2e-'))
        # The company file of the deployment of this service (docs/company.md). Without one, the service is the
        # example company of a clone.
        self.deployment = company
        # The layout of an install, so that the command finds the data: <install>/.runtime/host.
        self.install = self.base / 'install'
        self.data = safe_folder(self.install / '.runtime/host')
        self.home = self.base / 'home'
        self.process = self.relay = None
        self.output = self.base / 'service.log'
        # What the command printed, for the test of the names (ScratchCase.tearDownClass).
        self.printed: list[str] = []
        self.phones = 0

    def relay_first(self) -> None:
        """Start the stand-in relay before the service, for a test that writes its address into the data folder."""
        self.relay = Relay()

    def start(self) -> 'Scratch':
        self.data.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.home.mkdir()
        # The command asks only whether this file is there (Install.isInstalled). No test runs it: a command that
        # starts Python from the install (member, agent connect-chat) is not part of these tests.
        (self.install / 'scripts').mkdir()
        (self.install / 'scripts/host.py').write_text('# A scratch install of the end to end tests.\n')
        # The settings that the service reads at its start: the phones on (team_phones.SETTING), and no runner
        # (runner.SETTING), because the test is the harness.
        (self.data / 'team-phones').write_text('')
        (self.data / 'harness').write_text('off\n')
        helper = self.base / 'team-helper'
        named = os.environ.get(HELPER_VARIABLE)
        if named:
            shutil.copy(named, helper)
        else:
            helper.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(STAND_IN_HELPER))}\n')
        helper.chmod(0o700)
        self.relay = self.relay or Relay()
        self.environment = {
            'HOME': str(self.home), 'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'PYTHONUNBUFFERED': '1',
            'PYTHONDONTWRITEBYTECODE': '1', 'COCONUT_TEAM_HELPER': str(helper), 'COCONUT_INSTALL_DIR': str(self.install),
            'COCONUT_AGENTS_HOME': str(self.home / 'agents'), 'TMPDIR': str(self.base), 'LC_ALL': 'C',
        }
        if self.deployment is not None:
            if self.deployment['relay']['url'] == self.STAND_IN:
                self.deployment = dict(self.deployment, relay=dict(self.deployment['relay'], url=self.relay.url))
            (self.base / 'company.json').write_text(json.dumps(self.deployment))
            self.environment['COCONUTS_COMPANY'] = str(self.base / 'company.json')
        else:
            # Named, so that a company.json in the checkout of a developer is not the company of a test.
            self.environment['COCONUTS_COMPANY'] = str(ROOT / 'company.example.json')
        # A test run that ends without the teardown of its class still stops the service.
        atexit.register(self.stop)
        # Another process can take a spare port between the look for it and the start of the service. The service
        # then stops at once and says so, and the start tries again with other ports.
        for attempt in range(PORT_TRIES):
            self.port, self.tunnel_port = spare_port(), spare_port()
            if self.listening() or attempt == PORT_TRIES - 1:
                break
        if self.process.poll() is not None:
            text = self.log()
            self.stop()
            raise RuntimeError('The scratch service did not start:\n' + text)
        self.token = json.loads((self.data / 'gateway/bridge.json').read_text())['token']
        return self

    def listening(self) -> bool:
        """Start the service process on the chosen ports. True when it answers, False when it stopped because a
        port was taken. A service that runs and does not answer in START_SECONDS is an error."""
        with open(self.output, 'wb') as output:
            self.process = subprocess.Popen(
                [sys.executable, '-m', 'coconut', '--data-dir', str(self.data), '--port', str(self.port),
                 '--tunnel-port', str(self.tunnel_port)],
                cwd=BACKEND, env=self.environment, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + START_SECONDS
        while self.process.poll() is None:
            try:
                if request(self.port, 'GET', '/health', timeout=2) and (self.data / 'gateway/bridge.json').is_file():
                    return True
            except (OSError, Refused, http.client.HTTPException):
                pass
            if time.monotonic() > deadline:
                text = self.log()
                self.stop()
                raise RuntimeError('The scratch service did not answer:\n' + text)
            time.sleep(.05)
        return False

    def stop(self) -> None:
        """Stop the service, always: a clean stop first, then a kill. Then the relay and the folder go."""
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            process.send_signal(signal.SIGTERM)
            try:
                process.wait(STOP_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(STOP_SECONDS)
        if self.relay is not None:
            self.relay.close()
            self.relay = None
        shutil.rmtree(safe_folder(self.base), ignore_errors=True)
        atexit.unregister(self.stop)

    def log(self) -> str:
        try:
            return self.output.read_text(errors='replace')
        except OSError:
            return ''

    # The operator and the agent

    def mac(self, method: str, path: str, body=None):
        """A route for a tool of the Mac, with the token of the bridge file: what the `coconuts` command sends."""
        return request(self.port, method, path, body, {'Authorization': f'Bearer {self.token}'})

    def mac_status(self, method: str, path: str, body=None) -> int:
        try:
            self.mac(method, path, body)
        except Refused as refused:
            return refused.status
        return 200

    def tool(self, *arguments: str, stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess:
        """Run the built `coconuts` command against this service."""
        path = tool_path()
        if path is None:
            raise RuntimeError('The coconuts command is not built: cd mac && swift build --product CoconutTool.')
        result = subprocess.run([str(path), *arguments], env=self.environment, cwd=self.base, input=stdin,
                                capture_output=True, text=True, timeout=60)
        self.printed += [result.stdout, result.stderr]
        if check and result.returncode:
            raise AssertionError(f'coconuts {" ".join(arguments)} exited with {result.returncode}:\n'
                                 f'{result.stdout}{result.stderr}')
        return result

    def tool_json(self, *arguments: str, stdin: str | None = None):
        return json.loads(self.tool(*arguments, '--json', stdin=stdin).stdout)

    def company(self, name: str = 'Acme', member_name: str = 'Operator') -> dict:
        """Make a company on the stand-in relay, as `coconuts company create <name> --relay <address>` does."""
        return self.mac('POST', '/v1/team/rooms', {'name': name, 'member_name': member_name,
                                                   'relay': self.relay.url})['room']

    # The phone

    def pair(self, name: str, company: str | None = None) -> Phone:
        """Pair a phone of a member by code: the operator command makes the secret of a pairing link
        (`coconuts member invite`, server.py --pair), and the phone sends it through the tunnel listener."""
        arguments = [sys.executable, '-m', 'coconut', '--data-dir', str(self.data), '--pair', '--tunnel',
                     '--member', name] + (['--team', company] if company else [])
        result = subprocess.run(arguments, cwd=BACKEND, env=self.environment, capture_output=True, text=True,
                                timeout=60)
        self.printed += [result.stderr]
        if result.returncode:
            raise AssertionError(f'No pairing code for {name}:\n{result.stdout}{result.stderr}')
        code = result.stdout.split()[0]
        self.phones += 1
        peer = f'{self.phones:064x}'
        answer = request(self.tunnel_port, 'POST', '/v1/pair', {'code': code, 'device_name': f'Phone of {name}'},
                         {'X-Coconut-Peer': peer})
        phone = Phone(self, name, peer, answer['token'])
        phone.member = phone.get('/v1/team/rooms')['rooms'][0]['member']
        return phone

    # The harness

    def take(self, home: str, wait: float = WAIT_SECONDS) -> dict:
        """Take the next turn of an agent folder, as the adapter of a harness does. The wait is bounded."""
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            turns = self.mac('POST', '/v1/gateway/poll', {'home': home, 'wait': 2, 'active': []})['turns']
            if turns:
                return turns[0]
        raise AssertionError('No turn came for the stand-in harness.\n' + self.log())

    def answer(self, home: str, text: str, usage: dict | None = None) -> dict:
        """Take one turn, send one reply, and end the turn with what it used. No model runs."""
        turn = self.take(home)
        for event in ({'kind': 'typing'}, {'kind': 'send', 'message_id': 'reply-1', 'text': text},
                      dict({'kind': 'done', 'outcome': 'success'}, **({'usage': usage} if usage else {}))):
            sent = self.mac('POST', '/v1/gateway/events', dict(event, turn_id=turn['id']))
            if not sent.get('ok'):
                raise AssertionError(f'The service did not take the event {event["kind"]} of the turn.')
        return turn


def wait_for(read, what: str, seconds: float = WAIT_SECONDS):
    """Call `read` until it returns a true value, for a bounded time. The service ends a turn on its own thread, so
    its reply and its usage row come a moment after the last event of the harness."""
    deadline = time.monotonic() + seconds
    while True:
        value = read()
        if value:
            return value
        if time.monotonic() > deadline:
            raise AssertionError(f'Waited {seconds} seconds for {what}.')
        time.sleep(.05)


def forbidden_names(text: str) -> list[str]:
    """Each line of `text` with a name that scripts/generic_check.py keeps out of this repository, with no allowed
    use: what a scratch service and the command print for a made-up company names no real one."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    try:
        import generic_check
    finally:
        sys.path.remove(str(ROOT / 'scripts'))
    return [line for _, _, line in generic_check.findings(text, 'the output of an end to end test')]


class ScratchCase(unittest.TestCase):
    """One scratch service for the tests of a class, with the company Acme, its agent Juno, whose chat is connected,
    and the phones of two members, Ann and Ben. Each test leaves the settings of the company as it found them.

    When the tests of the class end, what the service and the command printed is read for the name of a real company
    (VISION.md, "What is decided", 1: Coconuts is for any company)."""

    COMPANY, AGENT = 'Acme', 'Juno'
    scratch: Scratch

    @classmethod
    def setUpClass(cls):
        cls.scratch = Scratch().start()
        try:
            cls.make_company()
            cls.ann, cls.ben = cls.scratch.pair('Ann'), cls.scratch.pair('Ben')
        except BaseException:
            cls.scratch.stop()
            raise

    @classmethod
    def make_company(cls):
        """Make the company, declare its agent for its folder, add the agent and connect its chat: the steps of
        `coconuts setup company`, as the routes that the command sends."""
        scratch = cls.scratch
        cls.room = scratch.company(cls.COMPANY)['room']
        cls.home = str(scratch.home / 'coconuts' / cls.COMPANY.lower())
        cls.agent = scratch.mac('POST', '/v1/team/bots', {'name': cls.AGENT, 'home': cls.home})['bot']['id']
        scratch.mac('POST', f'/v1/team/rooms/{cls.room}/bots', {'bot_id': cls.agent})
        scratch.mac('PATCH', f'/v1/team/bots/{cls.agent}', {'chat': True})

    @classmethod
    def tearDownClass(cls):
        try:
            found = forbidden_names(cls.scratch.log() + '\n'.join(cls.scratch.printed))
        finally:
            cls.scratch.stop()
        if found:
            raise AssertionError('Coconuts is for any company, but a scratch service or the command printed the '
                                 'name of a real one:\n' + '\n'.join(found[:10]))

    @property
    def base(self) -> str:
        return f'/v1/team/rooms/{self.room}'

    def space(self, phone: Phone) -> dict:
        """The company as the phone of a member reads it."""
        rooms = phone.get('/v1/team/rooms')['rooms']
        self.assertEqual(len(rooms), 1, 'A phone reads the one company of its member.')
        return rooms[0]

    def agent_chat(self, phone: Phone) -> str:
        """The route of the direct chat of a member with the agent of the company."""
        agents = self.space(phone)['bots']
        self.assertEqual([agent['name'] for agent in agents], [self.AGENT], 'The phone shows the agent that answers.')
        return f'{self.base}/directs/{agents[0]["id"]}'

    def usage_row(self, phone: Phone, chat: str, reply: dict) -> dict:
        """The usage row of the turn of a reply, as the phone reads it under the reply."""
        def read():
            return [turn for turn in phone.get(chat + '/usage')['turns'] if turn['message'] == reply['id']]
        return wait_for(read, 'the usage row of the turn')[0]

    def ask(self, phone, text: str, reply: str, usage: dict | None = None) -> tuple[str, dict]:
        """A member writes to the agent, and the stand-in harness answers. Return the route of the chat and the reply
        as the phone reads it."""
        chat = self.agent_chat(phone)
        sent = phone.send('POST', chat + '/messages', {'text': text})['message']
        self.assertEqual((sent['text'], sent['this_mac']), (text, True))
        turn = self.scratch.answer(self.home, reply, usage)
        self.assertEqual((turn['text'], turn['team']['member_name']), (text, phone.name),
                         'The harness gets the message of the member, with the name of the member.')
        found = wait_for(lambda: [message for message in phone.get(chat + '/messages')['messages']
                                  if message['text'] == reply], f'the reply {reply!r} on the phone')
        return chat, found[0]

    def reset_settings(self):
        self.scratch.mac('DELETE', f'{self.base}/settings')


def keys(value) -> list[str]:
    """The sorted field names of a JSON object, for a snapshot of what an installed phone reads."""
    return sorted(value)
