"""The desk of the review Mac (scripts/review_desk.py), with a `coconut` tool, a relay and a service that are fakes.

    python3 -m unittest discover -s scripts/tests
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import threading
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import review_desk  # noqa: E402

LINK = 'coconut://pair/' + 'a2b3c4d5' * 30
TOKEN = 'ab' * 32

# The fake tool keeps the members in a JSON file, and writes each call there.
FAKE_COCONUT = r'''#!/usr/bin/env python3
import json, os, sys
path = os.environ['FAKE_COCONUT']
state = json.load(open(path))
words = sys.argv[1:]
state['calls'].append(words)
state['installs'].append(os.environ.get('COCONUT_INSTALL_DIR'))
code = 0
if words[:2] == ['phones', '--json']:
    print(json.dumps({'members': state['members']}))
elif words[:2] == ['phones', 'remove']:
    state['members'] = [member for member in state['members'] if member['member'] != words[2]]
    print('{}')
elif words[0] == 'pair-link':
    if state.get('fail'):
        sys.stderr.write('The phones of the members are off on this Mac.\n')
        code = 1
    elif any(member['name'] == words[1] for member in state['members']):
        sys.stderr.write('A phone member of this company has the name %s: member ID x.\n' % words[1])
        code = 1
    else:
        number = len(state['calls'])
        state['members'].append({'team': words[2], 'room': 'room1', 'member': '%064x' % number, 'name': words[1],
                                 'created_at': state['now'], 'phones': []})
        picture = os.path.join(os.path.dirname(path), 'coconut-pair-%d.png' % number)
        open(picture, 'w').write('picture')
        print(json.dumps({'link': state['link'], 'png': picture, 'expires': 1}))
elif words[:2] == ['page', 'save']:
    if not os.path.isfile(words[words.index('--file') + 1]):
        sys.stderr.write('no file\n')
        code = 1
json.dump(state, open(path, 'w'))
sys.exit(code)
'''


class Fake(BaseHTTPRequestHandler):
    """The relay and the service in one server. `world` is shared with the test."""
    world: dict = {}

    def log_message(self, *words):
        pass

    def answer(self, status, body=None):
        data = b'' if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_one(self):
        world = self.world
        length = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        world['seen'].append((self.command, self.path, self.headers.get('Authorization'), body))
        if self.path.startswith('/v1/review/requests?'):
            if world.get('relay_status'):
                return self.answer(world['relay_status'])
            waiting, world['requests'] = world['requests'], []
            return self.answer(200, {'requests': waiting}) if waiting else self.answer(204)
        if self.path.startswith('/v1/review/requests/'):
            world['answers'][self.path.rsplit('/', 1)[1]] = body
            return self.answer(world.get('answer_status', 204))
        if self.path == '/v1/team/bots':
            return self.answer(200, {'bots': world['bots']})
        if self.path == '/v1/gateway/messages':
            world['messages'].append(body)
            return self.answer(200, {'recorded': world.get('recorded', True), 'reason': 'The agent does not answer.'})
        self.answer(404)

    do_GET = do_POST = handle_one


class DeskTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.world = Fake.world = {'seen': [], 'requests': [], 'answers': {}, 'messages': [], 'bots': []}
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Fake)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        address = f'http://127.0.0.1:{self.server.server_address[1]}'
        self.now = 1796893200.0  # 2026-12-10T09:00:00Z
        # The install with the bridge file of its service, the agent folder, the pages and the fake tool.
        self.install = self.folder / 'install'
        gateway = self.install / '.runtime' / 'host' / 'gateway'
        gateway.mkdir(parents=True)
        (gateway / 'bridge.json').write_text(json.dumps({'url': address, 'token': 'bridge'}))
        (gateway / 'bridge.json').chmod(0o600)
        self.home = self.folder / 'agent'
        self.home.mkdir()
        self.world['bots'] = [{'id': 'other', 'home': '/elsewhere'}, {'id': 'bot1', 'home': str(self.home)}]
        pages = self.folder / 'pages'
        pages.mkdir()
        for name in ('grow', 'ship', 'support'):
            (pages / f'{name}.html').write_text('<p>page</p>')
        tool = self.folder / 'coconut'
        tool.write_text(FAKE_COCONUT.replace('#!/usr/bin/env python3', '#!' + sys.executable))
        tool.chmod(0o700)
        self.tool_state = self.folder / 'tool.json'
        self.write_tool(members=[], calls=[], installs=[], link=LINK, now='2026-12-10T09:00:00.000000Z')
        os.environ['FAKE_COCONUT'] = str(self.tool_state)
        self.addCleanup(os.environ.pop, 'FAKE_COCONUT', None)
        # The folder of the desk.
        self.data = self.folder / 'desk'
        self.data.mkdir(mode=0o700)
        self.settings = {'space': 'Review', 'agent_home': str(self.home), 'install': str(self.install),
                         'coconut': str(tool), 'broker': address, 'pages': str(pages)}
        (self.data / 'host-token').write_text(TOKEN + '\n')
        (self.data / 'host-token').chmod(0o600)

    def write_tool(self, **values):
        state = json.loads(self.tool_state.read_text()) if self.tool_state.exists() else {}
        self.tool_state.write_text(json.dumps({**state, **values}))

    def tool(self) -> dict:
        return json.loads(self.tool_state.read_text())

    def desk(self, **settings) -> tuple[review_desk.Desk, io.StringIO]:
        (self.data / 'desk.json').write_text(json.dumps({**self.settings, **settings}))
        return review_desk.Desk(self.data, clock=lambda: self.now), self.enterContext(
            contextlib.redirect_stdout(io.StringIO()))

    def member(self, name, created, paired=None, member=None):
        return {'team': 'Review', 'room': 'room1', 'member': member or name.replace(' ', '-'), 'name': name,
                'created_at': created, 'phones': [{'id': 'phone', 'name': 'iPhone', 'paired_at': paired}] if paired else []}

    def test_a_request_gets_a_link_of_a_new_member(self):
        desk, output = self.desk()
        self.world['requests'] = [{'id': 'r1'}]
        self.assertEqual(desk.serve(wait=0), 1)
        self.assertEqual(self.world['answers'], {'r1': {'link': LINK}})
        tool = self.tool()
        self.assertIn(['pair-link', 'Reviewer 2026-12-10 1', 'Review', '--json'], tool['calls'])
        self.assertEqual(set(tool['installs']), {str(self.install)})
        # Each request to the relay has the host token.
        self.assertTrue(all(seen[2] == 'Bearer ' + TOKEN for seen in self.world['seen']))
        # The picture of the link is gone, and no output has the link or the token.
        self.assertEqual(list(self.folder.glob('coconut-pair-*.png')), [])
        self.assertNotIn('coconut://', output.getvalue())
        self.assertNotIn(TOKEN, output.getvalue())
        self.assertNotIn('coconut://', (self.data / 'state.json').read_text())
        self.assertEqual(stat.S_IMODE((self.data / 'state.json').stat().st_mode), 0o600)
        # The next member of the day has the next number, also after a restart of the desk.
        self.world['requests'] = [{'id': 'r2'}]
        self.desk()[0].serve(wait=0)
        self.assertIn(['pair-link', 'Reviewer 2026-12-10 2', 'Review', '--json'], self.tool()['calls'])

    def test_a_name_that_exists_gets_the_next_number(self):
        self.write_tool(members=[self.member('Reviewer 2026-12-10 1', '2026-12-10T08:59:00Z')])
        desk, _ = self.desk()
        self.assertEqual(desk.mint(), LINK)
        self.assertEqual(self.tool()['members'][-1]['name'], 'Reviewer 2026-12-10 2')

    def test_a_tool_that_fails_answers_the_request_with_an_error(self):
        self.write_tool(fail=True)
        desk, output = self.desk()
        self.world['requests'] = [{'id': 'r1'}]
        desk.serve(wait=0)
        self.assertEqual(self.world['answers'], {'r1': {'error': True}})
        self.assertIn('No link: coconut pair-link failed', output.getvalue())

    def test_no_request(self):
        desk, _ = self.desk()
        self.assertEqual(desk.serve(wait=0), 0)
        self.assertEqual(self.tool()['calls'], [])

    def test_a_relay_that_is_down_or_refuses(self):
        desk, _ = self.desk()
        for status, words in ((401, 'refused the host token'), (503, 'is off'), (500, 'answered 500')):
            self.world['relay_status'] = status
            with self.assertRaisesRegex(RuntimeError, words):
                desk.serve(wait=0)
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(OSError):
            desk.serve(wait=0)
        self.assertEqual(self.tool()['calls'], [])

    def test_the_run_loop_waits_and_tries_again_while_the_relay_is_down(self):
        desk, output = self.desk()
        self.world['relay_status'] = 503
        pauses = []

        def sleep(seconds):
            pauses.append(seconds)
            if len(pauses) == 6:
                raise KeyboardInterrupt

        # Only the pause of the desk is replaced. `review_desk.time` is the module `time`, and a `sleep` put into
        # it is the sleep of the whole process: `subprocess.run` of the desk polls with it while its `coconut`
        # ends, and on a busy Mac those polls came into `pauses` and failed this test now and then.
        clock = types.SimpleNamespace(**{name: getattr(review_desk.time, name) for name in dir(review_desk.time)
                                         if not name.startswith('__')})
        clock.sleep = sleep
        original, review_desk.time = review_desk.time, clock
        self.addCleanup(setattr, review_desk, 'time', original)
        with self.assertRaises(KeyboardInterrupt):
            desk.run()
        self.assertEqual(pauses, [5, 10, 20, 40, 60, 60])
        self.assertIn('The review desk of the relay is off.', output.getvalue())

    def test_the_first_messages_go_once_into_the_chat_of_each_new_member(self):
        self.write_tool(members=[self.member('Reviewer 2026-12-10 1', '2026-12-10T08:59:00Z', member='m' * 64),
                                 self.member('Somebody else', '2026-12-10T08:59:00Z')])
        desk, _ = self.desk(seed=['One.', 'Two.'])
        desk.seed()
        self.assertEqual([(m['chat_id'], m['text'], m['message_id'], m['kind'], m['home']) for m in self.world['messages']], [
            (f"bot1:team:room1:direct:{'m' * 64}", 'One.', f"review-seed-{'m' * 16}-0", 'send', str(self.home)),
            (f"bot1:team:room1:direct:{'m' * 64}", 'Two.', f"review-seed-{'m' * 16}-1", 'send', str(self.home))])
        self.assertIn(('POST', '/v1/gateway/messages', 'Bearer bridge'), [seen[:3] for seen in self.world['seen']])
        desk.seed()
        self.desk(seed=['One.', 'Two.'])[0].seed()
        self.assertEqual(len(self.world['messages']), 2)

    def test_a_chat_that_takes_no_message_is_tried_again(self):
        self.write_tool(members=[self.member('Reviewer 2026-12-10 1', '2026-12-10T08:59:00Z')])
        desk, output = self.desk()
        self.world['recorded'] = False
        desk.chores()
        self.assertIn('seed: The chat of Reviewer 2026-12-10 1 did not take a first message', output.getvalue())
        self.world['recorded'] = True
        desk.chores()
        self.assertEqual(json.loads((self.data / 'state.json').read_text())['seeded'], ['Reviewer-2026-12-10-1'])

    def test_removals(self):
        self.write_tool(members=[
            self.member('Reviewer 2026-12-08 1', '2026-12-08T08:00:00Z', paired='2026-12-08T08:01:00Z'),  # 49 hours
            self.member('Reviewer 2026-12-08 2', '2026-12-08T10:00:00Z', paired='2026-12-08T10:01:00Z'),  # 47 hours
            self.member('Reviewer 2026-12-10 1', '2026-12-10T07:30:00Z'),  # never paired, 90 minutes
            self.member('Reviewer 2026-12-10 2', '2026-12-10T08:30:00Z'),  # never paired, 30 minutes
            self.member('Ada', '2026-11-01T00:00:00Z', paired='2026-11-01T00:00:00Z'),  # not of the desk
        ])
        desk, _ = self.desk()
        desk.prune(False)
        self.assertEqual([m['name'] for m in self.tool()['members']],
                         ['Reviewer 2026-12-08 1', 'Reviewer 2026-12-08 2', 'Reviewer 2026-12-10 2', 'Ada'])
        desk.prune(True)
        self.assertEqual([m['name'] for m in self.tool()['members']],
                         ['Reviewer 2026-12-08 2', 'Reviewer 2026-12-10 2', 'Ada'])

    def test_a_message_in_the_chat_keeps_a_member(self):
        import sqlite3
        with sqlite3.connect(self.install / '.runtime' / 'host' / 'coconut.sqlite3') as db:
            db.execute('CREATE TABLE team_directs (room TEXT, member TEXT, updated_at TEXT)')
            db.execute("INSERT INTO team_directs VALUES ('room1', 'Reviewer-2026-12-08-1', '2026-12-10T08:00:00Z')")
        self.write_tool(members=[
            self.member('Reviewer 2026-12-08 1', '2026-12-08T08:00:00Z', paired='2026-12-08T08:01:00Z')])
        desk, _ = self.desk()
        desk.prune(True)
        self.assertEqual(len(self.tool()['members']), 1)

    def test_a_full_desk_removes_the_member_that_was_unused_the_longest(self):
        self.write_tool(members=[
            self.member('Reviewer 2026-12-09 1', '2026-12-09T12:00:00Z', paired='2026-12-09T12:01:00Z'),
            self.member('Reviewer 2026-12-09 2', '2026-12-09T08:00:00Z', paired='2026-12-09T08:01:00Z'),
            self.member('Ada', '2026-11-01T00:00:00Z', paired='2026-11-01T00:00:00Z')])
        desk, _ = self.desk(max_members=2)
        desk.mint()
        self.assertEqual([m['name'] for m in self.tool()['members']], ['Reviewer 2026-12-09 1', 'Ada', 'Reviewer 2026-12-10 1'])

    def test_the_pages_once_a_day_and_the_removals_at_the_quiet_hour(self):
        desk, _ = self.desk(quiet_hour=10)
        saves = lambda: [call for call in self.tool()['calls'] if call[:2] == ['page', 'save']]
        desk.chores()
        self.assertEqual([(call[call.index('--key') + 1], call[call.index('--title') + 1]) for call in saves()],
                         [('grow', 'Finance'), ('ship', 'Product'), ('support', 'Support')])
        first = saves()[0]
        self.assertEqual((first[first.index('--home') + 1], first[first.index('--audience') + 1],
                          first[first.index('--format') + 1]), (str(self.home), 'team', 'html'))
        desk.chores()
        self.assertEqual(len(saves()), 3)
        state = lambda: json.loads((self.data / 'state.json').read_text())
        self.assertNotIn('pruned', state())
        self.now += 3600  # 10:00 UTC
        desk.chores()
        self.assertEqual(state()['pruned'], '2026-12-10')
        self.now += 24 * 3600
        desk.chores()
        self.assertEqual(len(saves()), 6)
        self.assertEqual(state()['pages'], '2026-12-11')

    def test_a_page_that_fails_is_tried_again(self):
        (Path(self.settings['pages']) / 'ship.html').unlink()
        desk, output = self.desk()
        desk.chores()
        self.assertIn('pages: coconut page save failed for ship', output.getvalue())
        self.assertNotIn('pages', desk.state)

    def test_settings_and_the_token_file(self):
        with self.assertRaisesRegex(SystemExit, 'must name: space'):
            self.desk(space=None)
        with self.assertRaisesRegex(SystemExit, 'does not know: password'):
            self.desk(password='x')
        (self.data / 'host-token').chmod(0o644)
        desk, _ = self.desk()
        with self.assertRaisesRegex(SystemExit, 'mode 0600'):
            desk.serve(wait=0)

    def test_the_token_command_prints_only_the_hash(self):
        import hashlib
        fresh = self.folder / 'fresh'
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            review_desk.make_token(fresh)
            review_desk.make_token(fresh)
        token = (fresh / 'host-token').read_text().strip()
        self.assertRegex(token, r'^[0-9a-f]{64}$')
        self.assertEqual(stat.S_IMODE((fresh / 'host-token').stat().st_mode), 0o600)
        self.assertEqual(output.getvalue().split(), [hashlib.sha256(token.encode()).hexdigest()] * 2)


if __name__ == '__main__':
    unittest.main()
