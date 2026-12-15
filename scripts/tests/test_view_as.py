"""View as a member (backend/coconut/view_as.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut import view_as  # noqa: E402
from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402

ROOM, MAC, ANN, BEN, CAT = 'a' * 64, 'b' * 64, '1' * 64, '2' * 64, '3' * 64
BASE = f'/v1/team/rooms/{ROOM}'
QUEUE = {'kind': 'page', 'name': 'Queue', 'symbol': '', 'key': 'support'}
DESK = {'id': 'desk', 'name': 'Support desk', 'oneBar': False, 'tabs': [QUEUE, {'kind': 'chat', 'name': 'Chat', 'symbol': ''}]}
PLAIN = {'id': 'plain', 'name': 'No chat', 'oneBar': False, 'tabs': [QUEUE]}


class ViewAs(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        with self.service.transaction():
            self.service.db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile,
                created_at) VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            for member, name in ((ANN, 'Ann'), (BEN, 'Ben'), (CAT, 'Cat')):
                self.service.db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, ?, '')",
                                        (ROOM, member, name))
            self.service.db.execute('INSERT INTO bots (id, data) VALUES (?, ?)', ('agent1', json.dumps(
                {'id': 'agent1', 'name': 'Juno', 'folder': self.root + '/agent-folder', 'created_at': '', 'rank': 1})))
            self.service.db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)',
                                    (ROOM, 'agent1', 'e' * 64))
        self.service.team_request('PUT', BASE + '/settings', {'layouts': [DESK, PLAIN]})
        self.phone('PUT', '/v1/arrangement', {'arrangement': {'layout': 'plain', 'text': 'bigger'}}, BEN)
        # Ben has a group chat with Ann, and one with Cat that Ann is not in.
        self.shared = self.phone('POST', BASE + '/groups', {'name': 'Launch', 'members': [ANN]}, BEN)['group']
        self.other = self.phone('POST', BASE + '/groups', {'name': 'Secret plan', 'members': [CAT]}, BEN)['group']
        self.phone('POST', f'{BASE}/groups/{self.other["id"]}/messages', {'text': 'The private words.'}, BEN)

    def phone(self, method, path, data=None, member=ANN, room=ROOM):
        return self.service.phone_request(method, path, data or {}, (room, member))

    def test_a_member_views_another_member_after_a_start_and_each_start_is_a_line(self):
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', f'{BASE}/view-as/{BEN}')
        self.assertEqual(refused.exception.status, 409)
        started = self.phone('POST', BASE + '/view-as', {'member': BEN})
        self.assertEqual((started['member'], started['name']), (BEN, 'Ben'))
        got = self.phone('GET', f'{BASE}/view-as/{BEN}')
        self.assertEqual((got['member'], got['name'], got['private_chats']), (BEN, 'Ben', False))
        self.assertEqual(got['layout'], {'id': 'plain', 'name': 'No chat', 'by': 'choice', 'oneBar': False,
                                         'tabs': [QUEUE]})
        self.assertEqual(got['text'], {'value': 'bigger', 'by': 'choice'})
        self.assertEqual(got['pages'], [])
        # The chat that Ann is in has its name. The other chat of Ben is a row with nothing of it.
        named = [chat for chat in got['chats'] if not chat['private']]
        closed = [chat for chat in got['chats'] if chat['private']]
        self.assertEqual([(chat['kind'], chat['id'], chat['name']) for chat in named],
                         [('group', self.shared['id'], 'Launch')])
        self.assertEqual([sorted(chat) for chat in closed], [['at', 'kind', 'private']])
        self.assertNotIn('Secret plan', json.dumps(got))
        self.assertNotIn('The private words.', json.dumps(got))
        # Ann is no admin of anything: each member views each other member. Ben views Ann too.
        self.phone('POST', BASE + '/view-as', {'member': ANN}, BEN)
        self.assertEqual(self.phone('GET', f'{BASE}/view-as/{ANN}', member=BEN)['layout']['id'], 'desk')
        # The operator reads each start, and a member reads who looked at the own view.
        views = self.service.team_request('GET', BASE + '/view-as', {})['views']
        self.assertEqual([(view['viewer_name'], view['member_name']) for view in views], [('Ben', 'Ann'), ('Ann', 'Ben')])
        mine = self.phone('GET', BASE + '/view-as', member=BEN)['views']
        self.assertEqual([(view['viewer'], view['viewer_name']) for view in mine], [(ANN, 'Ann')])
        self.assertEqual(self.phone('GET', BASE + '/view-as', member=CAT)['views'], [])
        log = Path(self.root) / 'spaces' / ROOM / 'view-as.log'
        self.assertEqual((len(log.read_text().splitlines()), log.stat().st_mode & 0o777), (2, 0o600))

    def test_the_one_switch_for_private_chats_is_off_and_adds_only_a_name_and_a_line(self):
        self.assertFalse(view_as.INCLUDE_PRIVATE_CHATS)
        self.phone('POST', BASE + '/view-as', {'member': BEN})
        self.addCleanup(setattr, view_as, 'INCLUDE_PRIVATE_CHATS', False)
        view_as.INCLUDE_PRIVATE_CHATS = True
        got = self.phone('GET', f'{BASE}/view-as/{BEN}')
        closed = [chat for chat in got['chats'] if chat['private']]
        self.assertEqual([(chat['name'], chat['line']) for chat in closed], [('Secret plan', 'The private words.')])
        self.assertTrue(got['private_chats'])

    def test_no_setting_and_no_variable_turns_the_switch_on(self):
        """The owner's call of 2026-12-14: a view keeps the private chats of a member closed. The switch is a constant
        of the code. A settings file, a route, a variable of the environment and a field of a request leave it off,
        and the service sends no title and no word of a private chat to another member."""
        import ast
        import inspect
        source = inspect.getsource(view_as)
        writes = [node for node in ast.walk(ast.parse(source))
                  if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign, ast.NamedExpr, ast.Global, ast.Delete))
                  and 'INCLUDE_PRIVATE_CHATS' in ast.dump(node)]
        self.assertEqual([ast.unparse(node) for node in writes], ['INCLUDE_PRIVATE_CHATS = False'],
                         'The switch is written once, as the literal False.')
        for read in ('os.environ', 'getenv', 'json.load', 'read_bytes'):
            self.assertNotIn(read, source, 'The module reads no variable and no file that could set the switch.')
        backend = Path(view_as.__file__).parent
        named = sorted(path.name for path in backend.rglob('*.py') if 'INCLUDE_PRIVATE_CHATS' in path.read_text())
        self.assertEqual(named, ['view_as.py'], 'No other part of the service reads or sets the switch.')
        tool = Path(__file__).resolve().parents[2] / 'mac' / 'Sources'
        self.assertEqual([str(path) for path in tool.rglob('*.swift')
                          if 'INCLUDE_PRIVATE' in path.read_text() or 'private_chats' in path.read_text()], [],
                         'The command has no word for the switch.')
        # Ben also has a direct chat with the agent, with a title and words of its own.
        with self.service.lock:
            direct = self.service._phone_space(self.service.team_store.room(ROOM), BEN).get('bot_directs', [])
        secrets = ['Secret plan', 'The private words.'] + [chat['bot_name'] for chat in direct]

        def closed():
            self.phone('POST', BASE + '/view-as', {'member': BEN})
            got = self.phone('GET', f'{BASE}/view-as/{BEN}', {'private_chats': 'true', 'include_private_chats': '1'})
            self.assertIs(got['private_chats'], False)
            rows = [chat for chat in got['chats'] if chat['private']]
            self.assertGreaterEqual(len(rows), 1)
            self.assertEqual({tuple(sorted(chat)) for chat in rows}, {('at', 'kind', 'private')})
            for secret in secrets:
                self.assertNotIn(secret, json.dumps(got))
        closed()
        # A settings file that a person edited by hand, with the switch under each name that it could have.
        settings = Path(self.root) / 'spaces' / ROOM / 'settings.json'
        self.service.team_request('PUT', BASE + '/settings', {'features': {'group_chats': True}})
        self.assertTrue(settings.is_file())
        kept = json.loads(settings.read_text())
        on = {'INCLUDE_PRIVATE_CHATS': True, 'include_private_chats': True, 'private_chats': True}
        settings.write_text(json.dumps({**kept, **on, 'features': {**kept.get('features', {}), **on}}))
        closed()
        # The route of the settings (`coconuts company settings set`) refuses a switch that the company does not have.
        for body in ({'features': {'private_chats': True}}, {'features': {'include_private_chats': True}},
                     {'private_chats': True}, {'INCLUDE_PRIVATE_CHATS': True}):
            with self.assertRaises(ServiceError) as refused:
                self.service.team_request('PUT', BASE + '/settings', body)
            self.assertEqual(refused.exception.status, 400, body)
        # A phone cannot ask for it either: the start and the view take no such field.
        self.phone('POST', BASE + '/view-as', {'member': BEN, 'private_chats': True, 'include_private_chats': True})
        os.environ['INCLUDE_PRIVATE_CHATS'] = os.environ['COCONUT_INCLUDE_PRIVATE_CHATS'] = '1'
        self.addCleanup(os.environ.pop, 'INCLUDE_PRIVATE_CHATS', None)
        self.addCleanup(os.environ.pop, 'COCONUT_INCLUDE_PRIVATE_CHATS', None)
        closed()
        self.assertIs(view_as.INCLUDE_PRIVATE_CHATS, False)

    def test_a_view_only_reads(self):
        self.phone('POST', BASE + '/view-as', {'member': BEN})
        own = Path(self.root) / 'members' / BEN / 'layout.json'
        before = own.read_text()
        for method, path in (('PUT', f'{BASE}/view-as/{BEN}'), ('POST', f'{BASE}/view-as/{BEN}'),
                             ('DELETE', f'{BASE}/view-as/{BEN}'), ('PATCH', f'{BASE}/view-as/{BEN}'),
                             ('POST', f'{BASE}/view-as/{BEN}/messages'), ('PUT', BASE + '/view-as'),
                             ('GET', f'{BASE}/view-as/{BEN}/directs')):
            with self.assertRaises(ServiceError) as refused:
                self.phone(method, path, {'arrangement': {'layout': 'desk'}, 'text': 'In the name of Ben.'})
            self.assertEqual(refused.exception.status, 405, (method, path))
        self.assertEqual(own.read_text(), before)
        # The routes of the viewer are those of the viewer: a write of the layout changes the file of Ann only.
        self.phone('PUT', '/v1/arrangement', {'arrangement': {'layout': 'plain'}})
        self.assertEqual(own.read_text(), before)
        # No route reads the messages of the chat that the viewer is not in.
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', f'{BASE}/groups/{self.other["id"]}/messages')
        self.assertEqual(refused.exception.status, 404)

    def test_a_phone_outside_the_space_and_a_member_that_is_none_are_refused(self):
        other, eve = 'c' * 64, '9' * 64
        for method, path in (('POST', BASE + '/view-as'), ('GET', f'{BASE}/view-as/{BEN}'), ('GET', BASE + '/view-as')):
            with self.assertRaises(ServiceError) as refused:
                self.phone(method, path, {'member': BEN}, eve, other)
            self.assertEqual(refused.exception.status, 403, path)
        for member, status in ((eve, 404), ('Ben', 404), (None, 404), (ANN, 400)):
            with self.assertRaises(ServiceError) as refused:
                self.phone('POST', BASE + '/view-as', {'member': member})
            self.assertEqual(refused.exception.status, status, member)
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', f'{BASE}/view-as/{eve}')
        self.assertEqual(refused.exception.status, 409)
        self.assertFalse((Path(self.root) / 'spaces' / ROOM / 'view-as.log').exists())
        with self.assertRaises(ServiceError) as refused:
            self.service.team_request('GET', f'/v1/team/rooms/{other}/view-as', {})
        self.assertEqual(refused.exception.status, 404)

    def test_a_start_ends_after_an_hour(self):
        self.phone('POST', BASE + '/view-as', {'member': BEN})
        key = (ROOM, ANN, BEN)
        self.service._view_started = {key: self.service._view_started[key] - view_as.START_SECONDS - 1}
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', f'{BASE}/view-as/{BEN}')
        self.assertEqual(refused.exception.status, 409)


if __name__ == '__main__':
    unittest.main()
