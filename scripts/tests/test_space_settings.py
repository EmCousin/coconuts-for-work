"""The settings of a space (backend/coconut/space_settings.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402
from coconut.space_settings import CHAT, COSTS_OFF, DEFAULTS, checked_layouts, checked_projects, layouts_of, member_layout, resolved, tabs_of  # noqa: E402

ROOM, MAC, ANN, BEN = 'a' * 64, 'b' * 64, '1' * 64, '2' * 64
BASE = f'/v1/team/rooms/{ROOM}'


class Resolved(unittest.TestCase):
    def test_no_file_is_the_defaults(self):
        self.assertEqual(resolved(None), DEFAULTS)
        self.assertEqual(DEFAULTS, {'features': {'ai_spend': True, 'group_chats': True, 'chat_costs': True, 'release_log': True},
                                    'projects': []})

    def test_a_file_changes_only_its_valid_fields(self):
        got = resolved({'features': {'ai_spend': False, 'chat_costs': 'no', 'more': True}, 'theme': 'red',
                        'tabs': [{'id': 'finance', 'shown': False}]})
        self.assertEqual(got, {'features': {'ai_spend': False, 'group_chats': True, 'chat_costs': True, 'release_log': True},
                               'projects': []})
        self.assertEqual(resolved({'features': []}), DEFAULTS)

    def test_a_file_has_each_valid_project_once_in_its_order(self):
        got = resolved({'projects': [{'id': 'store', 'name': ' Store '}, {'id': 'Bad id', 'name': 'X'},
                                     {'id': 'app', 'name': 'App'}, {'id': 'store', 'name': 'Again'}, 'app']})
        self.assertEqual(got['projects'], [{'id': 'store', 'name': 'Store'}, {'id': 'app', 'name': 'App'}])
        self.assertEqual(resolved({'projects': {'id': 'store'}})['projects'], [])

    def test_projects_that_are_not_valid_are_refused(self):
        for bad in ({'id': 'store'}, [{'id': 'store', 'name': ''}], [{'id': 'a', 'name': 'A'}, {'id': 'a', 'name': 'B'}],
                    [{'id': 'a', 'name': 'A', 'folder': '/'}], [{'id': f'p{n}', 'name': 'P'} for n in range(21)]):
            with self.assertRaises(ServiceError) as refused:
                checked_projects(bad)
            self.assertEqual(refused.exception.status, 400)
        self.assertEqual(checked_projects([]), [])



FINANCE = {'kind': 'page', 'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}
QUEUE = {'kind': 'page', 'name': 'Queue', 'symbol': '', 'key': 'support'}
DESK = {'id': 'desk', 'name': 'Support desk', 'oneBar': False, 'tabs': [QUEUE, dict(CHAT, name='Talk'), FINANCE]}
PLAIN = {'id': 'plain', 'name': 'No chat', 'oneBar': False, 'tabs': [FINANCE]}


class Layouts(unittest.TestCase):
    def test_a_list_of_before_gets_chat_last_and_a_list_with_a_kind_is_the_whole_bar(self):
        old = [{'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}, {'name': 'x'}, 'y',
               {'name': 'Again', 'key': 'grow'}]
        self.assertEqual(tabs_of(old), [FINANCE, CHAT])
        self.assertEqual(tabs_of([]), [CHAT])
        self.assertEqual(tabs_of(None), [CHAT])
        self.assertEqual(tabs_of([{'kind': 'chat', 'name': 'Talk'}, dict(FINANCE), {'kind': 'chat'}, {'kind': 'home'}]),
                         [dict(CHAT, name='Talk'), FINANCE])
        self.assertEqual(tabs_of([dict(FINANCE)]), [FINANCE])
        many = [{'name': f'P{n}', 'key': f'p{n}'} for n in range(20)]
        self.assertEqual(len(tabs_of(many)), 12)
        self.assertEqual(tabs_of(many)[-1], CHAT)

    def test_a_space_file_of_before_is_the_layouts_default_and_one_bar(self):
        got = layouts_of({'tabs': []}, [{'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}])
        self.assertEqual(got, {'layouts': [{'id': 'default', 'name': 'Default', 'oneBar': False, 'tabs': [FINANCE, CHAT]},
                                           {'id': 'one-bar', 'name': 'One bar', 'oneBar': True, 'tabs': []}],
                               'default': 'default', 'configured': False})

    def test_a_space_file_with_layouts_reads_each_valid_one(self):
        got = layouts_of({'layouts': [DESK, {'id': 'Bad ID'}, 'x', dict(DESK, name='Twice'),
                                      {'id': 'bar', 'oneBar': True}], 'default': 'gone'}, None)
        self.assertEqual(got['layouts'], [DESK, {'id': 'bar', 'name': 'bar', 'oneBar': True, 'tabs': []}])
        self.assertEqual((got['default'], got['configured']), ('desk', True))
        self.assertFalse(layouts_of({'layouts': ['x']}, None)['configured'])

    def test_a_member_that_the_company_placed_says_so_until_the_member_chooses(self):
        config = layouts_of({'layouts': [DESK, PLAIN]}, None)
        self.assertEqual(member_layout(config, {'layout': 'plain', 'placed': 'plain'}), ('plain', 'company'))
        self.assertEqual(member_layout(config, {'layout': 'desk', 'placed': 'plain'}), ('desk', 'choice'))
        self.assertEqual(member_layout(config, {'placed': 'plain'}), ('desk', 'default'))

    def test_a_member_is_on_the_chosen_layout_or_the_default(self):
        config = layouts_of(None, [])
        self.assertEqual(member_layout(config, None), ('default', 'default'))
        self.assertEqual(member_layout(config, {'layout': 'one-bar'}), ('one-bar', 'choice'))
        self.assertEqual(member_layout(config, {'layout': 'gone', 'oneBar': True, 'version': 2}), ('default', 'default'))
        # The one bar of before the layouts, and own tabs of before, which nothing reads.
        self.assertEqual(member_layout(config, {'oneBar': True, 'version': 2}), ('one-bar', 'one_bar'))
        self.assertEqual(member_layout(config, {'oneBar': True}), ('default', 'default'))
        self.assertEqual(member_layout(config, {'tabs': [{'name': 'Mine', 'key': 'mine'}]}), ('default', 'default'))
        self.assertEqual(member_layout(layouts_of({'layouts': [DESK]}, None), {'oneBar': True, 'version': 2}),
                         ('desk', 'default'))

    def test_layouts_that_are_not_valid_are_refused(self):
        self.assertEqual(checked_layouts([DESK, {'id': 'bar', 'oneBar': True}]),
                         [DESK, {'id': 'bar', 'name': 'bar', 'oneBar': True, 'tabs': []}])
        for bad in ([], 'desk', [DESK, DESK], [{'id': 'Bad'}], [dict(DESK, more=1)], [dict(DESK, name='')],
                    [dict(DESK, oneBar='no')], [{'id': 'empty'}], [dict(DESK, tabs=[FINANCE, FINANCE])],
                    [dict(DESK, tabs=[CHAT, CHAT])], [dict(DESK, tabs=[{'kind': 'home', 'name': 'Home'}])],
                    [dict(DESK, tabs=[dict(FINANCE, key='../x')])], [dict(DESK, tabs=[dict(FINANCE, icon='x')])],
                    [dict(DESK, tabs=[dict(FINANCE, name='a\tb' * 20)])], [dict(DESK, tabs=[dict(CHAT, key='chat')])],
                    [dict(DESK, tabs=[{'kind': 'page', 'name': f'P{n}', 'symbol': '', 'key': f'p{n}'}
                                      for n in range(13)])],
                    [{'id': f'l{n}', 'oneBar': True} for n in range(13)]):
            with self.assertRaises(ServiceError) as refused:
                checked_layouts(bad)
            self.assertEqual(refused.exception.status, 400, bad)


class Routes(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        with self.service.transaction():
            self.service.db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile,
                created_at) VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            for member, name in ((ANN, 'Ann'), (BEN, 'Ben')):
                self.service.db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, ?, '')",
                                        (ROOM, member, name))
            self.folder = Path(self.root) / 'agent-folder'
            self.service.db.execute('INSERT INTO bots (id, data) VALUES (?, ?)', ('agent1', json.dumps(
                {'id': 'agent1', 'name': 'Juno', 'folder': str(self.folder), 'created_at': '', 'rank': 1})))
            self.service.db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)',
                                    (ROOM, 'agent1', 'e' * 64))
        self.file = Path(self.root) / 'spaces' / ROOM / 'settings.json'
        self.layout = self.folder / 'layout.json'
        self.own = Path(self.root) / 'members' / ANN / 'layout.json'

    def arrangement(self, method='GET', value=None, member=ANN):
        return self.service.phone_request(method, '/v1/arrangement', {} if value is None else {'arrangement': value},
                                          (ROOM, member))

    def tool(self, method, data=None):
        return self.service.team_request(method, BASE + '/settings', data or {})

    def phone(self, method, path, data=None):
        return self.service.phone_request(method, BASE + path, data or {}, (ROOM, ANN))

    def test_a_space_without_a_file_has_the_defaults_and_no_read_writes_one(self):
        got = self.tool('GET')
        self.assertEqual((got['settings']['features'], got['defaults'], got['configured']),
                         (DEFAULTS['features'], DEFAULTS, False))
        self.assertEqual([layout['id'] for layout in got['settings']['layouts']], ['default', 'one-bar'])
        self.assertEqual(got['settings']['default'], 'default')
        self.assertEqual(self.phone('GET', '/settings')['settings'], got['settings'])
        self.assertFalse(self.file.exists())
        self.assertFalse(self.layout.exists())

    def test_a_change_is_in_the_file_and_each_phone_reads_it(self):
        got = self.tool('PUT', {'features': {'chat_costs': False}})
        self.assertEqual(got['settings']['features'], {'ai_spend': True, 'group_chats': True, 'chat_costs': False, 'release_log': True})
        self.assertEqual(json.loads(self.file.read_text()), {'features': got['settings']['features']})
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.phone('GET', '/settings')['settings'], got['settings'])
        # A second change keeps what it does not name.
        self.tool('PUT', {'features': {'group_chats': False}})
        self.assertEqual(self.tool('GET')['settings']['features'],
                         {'ai_spend': True, 'group_chats': False, 'chat_costs': False, 'release_log': True})
        # A refused change writes nothing.
        before = self.file.read_text()
        with self.assertRaises(ServiceError):
            self.tool('PUT', {'features': {'ai_spend': False, 'projects': True}})
        self.assertEqual(self.file.read_text(), before)
        self.assertEqual(self.tool('DELETE')['settings']['features'], DEFAULTS['features'])
        self.assertFalse(self.file.exists())

    def test_the_company_sets_the_layouts_in_the_space_file_and_a_refusal_writes_nothing(self):
        self.layout.parent.mkdir()
        self.layout.write_text(json.dumps({'tabs': [{'name': 'Old', 'symbol': '', 'key': 'old'}], 'note': 'kept'}))
        # A space file of before is the layout Default, with Chat last.
        first = self.tool('GET')['settings']['layouts'][0]
        self.assertEqual(first['tabs'], [{'kind': 'page', 'name': 'Old', 'symbol': '', 'key': 'old'}, CHAT])
        got = self.tool('PUT', {'layouts': [PLAIN, DESK], 'default': 'desk', 'features': {'ai_spend': False}})
        self.assertEqual((got['settings']['layouts'], got['settings']['default'], got['configured']),
                         ([PLAIN, DESK], 'desk', True))
        file = json.loads(self.layout.read_text())
        self.assertEqual((file['layouts'], file['default'], file['note']), ([PLAIN, DESK], 'desk', 'kept'))
        # An app of before the layouts reads the page tabs of the default layout.
        self.assertEqual(file['tabs'], [{'name': 'Queue', 'symbol': '', 'key': 'support'},
                                        {'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}])
        before = self.layout.read_text(), self.file.read_text()
        for bad in ({'default': 'gone'}, {'layouts': [PLAIN], 'features': {'projects': True}},
                    {'layouts': [dict(PLAIN, tabs=[])]}, {'features': {'ai_spend': True}, 'layouts': []}, {'tabs': []}):
            with self.assertRaises(ServiceError) as refused:
                self.tool('PUT', bad)
            self.assertEqual(refused.exception.status, 400, bad)
        self.assertEqual((self.layout.read_text(), self.file.read_text()), before)
        # A default that the new list lacks becomes its first layout.
        self.assertEqual(self.tool('PUT', {'layouts': [PLAIN]})['settings']['default'], 'plain')
        self.assertEqual(json.loads(self.layout.read_text())['tabsBefore'], [{'name': 'Old', 'symbol': '', 'key': 'old'}])
        # A reset gives the company the tabs that it had before its first layouts, not those of its last default.
        got = self.tool('DELETE')
        self.assertEqual(([layout['id'] for layout in got['settings']['layouts']], got['configured']),
                         (['default', 'one-bar'], False))
        self.assertEqual(got['settings']['layouts'][0]['tabs'],
                         [{'kind': 'page', 'name': 'Old', 'symbol': '', 'key': 'old'}, CHAT])
        self.assertEqual(json.loads(self.layout.read_text()),
                         {'tabs': [{'name': 'Old', 'symbol': '', 'key': 'old'}], 'note': 'kept'})

    def test_a_reset_of_layouts_of_before_the_copy_keeps_the_tabs_of_the_last_default(self):
        """A company whose layouts were set before the service kept `tabsBefore` loses no tab by a reset: Default has
        the page tabs of its last default layout. A company file with no tabs of its own has none after it either."""
        self.layout.parent.mkdir()
        self.layout.write_text(json.dumps({'layouts': [PLAIN], 'default': 'plain',
                                           'tabs': [{'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}]}))
        self.assertEqual(self.tool('DELETE')['settings']['layouts'][0]['tabs'], [FINANCE, CHAT])
        self.layout.write_text('{"note": "kept"}')
        before = self.tool('GET')['settings']['layouts']
        self.tool('PUT', {'layouts': [PLAIN, DESK]})
        self.assertIsNone(json.loads(self.layout.read_text())['tabsBefore'])
        self.assertEqual(self.tool('DELETE')['settings']['layouts'], before)
        self.assertEqual(json.loads(self.layout.read_text()), {'note': 'kept'})

    def test_a_space_with_no_folder_of_its_own_keeps_no_layouts(self):
        with self.service.transaction():
            self.service.db.execute('DELETE FROM team_shares')
        with self.assertRaises(ServiceError) as refused:
            self.tool('PUT', {'layouts': [PLAIN]})
        self.assertEqual(refused.exception.status, 409)
        self.tool('PUT', {'features': {'ai_spend': False}})
        with self.assertRaises(ServiceError) as refused:
            self.tool('PUT', {'projects': [{'id': 'store', 'name': 'Store'}]})
        self.assertEqual(refused.exception.status, 409)
        self.tool('DELETE')

    def test_the_company_sets_the_projects_and_each_has_a_folder_in_the_space(self):
        store, app = {'id': 'store', 'name': 'Store'}, {'id': 'app', 'name': 'App'}
        got = self.tool('PUT', {'projects': [store, app]})
        self.assertEqual(got['settings']['projects'], [store, app])
        self.assertEqual(json.loads(self.file.read_text())['projects'], [store, app])
        for ident in ('store', 'app'):
            self.assertTrue((self.folder / 'projects' / ident).is_dir())
        self.assertEqual(self.phone('GET', '/settings')['settings']['projects'], [store, app])
        self.assertEqual(self.service.space_projects(ROOM), [store, app])
        # A change of a switch keeps the projects, and a refusal changes nothing.
        self.tool('PUT', {'features': {'ai_spend': False}})
        with self.assertRaises(ServiceError):
            self.tool('PUT', {'projects': [store, store], 'features': {'ai_spend': True}})
        got = self.tool('GET')['settings']
        self.assertEqual((got['projects'], got['features']['ai_spend']), ([store, app], False))
        # An empty list is a space with no project: the file loses the field, and the folders stay.
        self.tool('PUT', {'projects': []})
        self.assertNotIn('projects', json.loads(self.file.read_text()))
        self.assertTrue((self.folder / 'projects' / 'store').is_dir())
        self.tool('PUT', {'projects': [store]})
        self.tool('DELETE')
        self.assertEqual(self.tool('GET')['settings']['projects'], [])

    def test_a_member_chooses_one_of_the_layouts_and_no_own_tabs(self):
        self.tool('PUT', {'layouts': [DESK, PLAIN, {'id': 'one-bar', 'name': 'One bar', 'oneBar': True}]})
        space = self.arrangement()['space']
        self.assertEqual((space['layout'], space['by'], space['default']), ('desk', 'default', 'desk'))
        self.assertEqual([layout['id'] for layout in space['layouts']], ['desk', 'plain', 'one-bar'])
        self.assertEqual(space['tabs'], [{'name': 'Queue', 'symbol': '', 'key': 'support'},
                                         {'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}])
        self.arrangement('PUT', {'layout': 'plain', 'text': 'bigger'})
        space = self.arrangement()['space']
        self.assertEqual((space['layout'], space['by']), ('plain', 'choice'))
        self.assertEqual(space['tabs'], [{'name': 'Finance', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}])
        # Ben chose nothing and follows the default.
        self.assertEqual(self.arrangement(member=BEN)['space']['layout'], 'desk')
        for bad, status in (({'layout': 'gone'}, 400), ({'layout': 7}, 400),
                            ({'layout': 'plain', 'tabs': [{'name': 'Mine', 'symbol': '', 'key': 'mine'}]}, 403),
                            ({'layout': 'plain', 'oneBar': True, 'version': 2}, 403)):
            with self.assertRaises(ServiceError) as refused:
                self.arrangement('PUT', bad)
            self.assertEqual(refused.exception.status, status, bad)
        self.assertEqual(json.loads(self.own.read_text()), {'layout': 'plain', 'text': 'bigger'})
        # The company removes the layout: the member is on the default, and the file keeps the old choice unread.
        self.tool('PUT', {'layouts': [DESK]})
        space = self.arrangement()['space']
        self.assertEqual((space['layout'], space['by']), ('desk', 'default'))
        self.assertEqual(json.loads(self.own.read_text())['layout'], 'plain')
        self.arrangement('PUT', {'text': 'normal'})

    def test_the_own_tabs_and_one_bar_of_before_stay_in_the_file_unread(self):
        self.own.parent.mkdir(parents=True)
        mine = {'version': 2, 'oneBar': True, 'tabs': [{'name': 'Mine', 'symbol': '', 'key': 'mine'}]}
        self.own.write_text(json.dumps(mine))
        got = self.arrangement()
        self.assertEqual(got['arrangement'], mine)
        # The one bar of before is the layout One bar; the own tabs count for nothing.
        self.assertEqual((got['space']['layout'], got['space']['by']), ('one-bar', 'one_bar'))
        # A write that keeps both as they are goes, and a change of one is refused.
        self.arrangement('PUT', dict(mine, text='bigger'))
        self.arrangement('PUT', dict(mine, layout='default'))
        self.assertEqual(self.arrangement()['space']['by'], 'choice')
        for change in ({'tabs': []}, {'oneBar': False}):
            with self.assertRaises(ServiceError) as refused:
                self.arrangement('PUT', dict(mine, layout='default', **change))
            self.assertEqual(refused.exception.status, 403, change)
        without = {key: value for key, value in mine.items() if key != 'tabs'}
        with self.assertRaises(ServiceError):
            self.arrangement('PUT', without)
        self.assertEqual(json.loads(self.own.read_text()), dict(mine, layout='default'))

    def test_a_phone_reads_and_never_writes(self):
        for method in ('PUT', 'DELETE', 'POST'):
            with self.assertRaises(ServiceError) as refused:
                self.phone(method, '/settings', {'features': {'ai_spend': False}})
            self.assertGreaterEqual(refused.exception.status, 400, method)
        self.assertFalse(self.file.exists())
        with self.assertRaises(ServiceError):
            self.service.phone_request('GET', f'/v1/team/rooms/{"c" * 64}/settings', {}, (ROOM, ANN))

    def test_a_mac_of_before_refuses_the_route_in_the_way_that_the_app_reads_as_the_defaults(self):
        # A service without this route sends a phone its refusal for a route that it does not know: 503 with the code
        # `team_only`. The app (exact/app.ts, loadSpaceSettings) takes that, and a 404, as each switch on.
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', '/a-route-of-a-later-version')
        self.assertEqual((refused.exception.status, refused.exception.details.get('code')), (503, 'team_only'))

    def test_a_file_that_does_not_read_is_the_defaults_with_a_reason(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('[1, 2')
        got = self.tool('GET')
        self.assertEqual(got['settings']['features'], DEFAULTS['features'])
        self.assertIn('settings.json', got['error'])
        self.file.write_text('{"features": {"ai_spend": false}}')
        self.assertNotIn('error', self.tool('GET'))
        self.assertFalse(self.tool('GET')['settings']['features']['ai_spend'])

    def test_an_unknown_space_is_not_found(self):
        for space in ('c' * 64, '..', 'x'):
            with self.assertRaises(ServiceError) as refused:
                self.service.team_request('GET', f'/v1/team/rooms/{space}/settings', {})
            self.assertEqual(refused.exception.status, 404, space)

    def test_the_spend_off_answers_a_phone_as_a_mac_without_the_route(self):
        self.assertIn('total', self.phone('GET', '/spend'))
        self.tool('PUT', {'features': {'ai_spend': False}})
        with self.assertRaises(ServiceError) as refused:
            self.phone('GET', '/spend')
        self.assertEqual(refused.exception.status, 404)
        # The tool of the Mac still reads the spend.
        self.assertIn('total', self.service.spend_report())

    def test_group_chats_off_shows_a_phone_none_and_refuses_a_new_one_and_keeps_the_others(self):
        made = self.phone('POST', '/groups', {'name': 'Launch', 'members': [BEN]})['group']

        def view():
            return self.service.phone_request('GET', '/v1/team/rooms', {}, (ROOM, ANN))['rooms'][0]
        self.assertEqual([group['id'] for group in view()['groups']], [made['id']])
        self.assertIn('group_people', view())
        self.tool('PUT', {'features': {'group_chats': False}})
        # The room view of a phone is that of a Mac from before the group chats: the app lists none and offers none.
        self.assertNotIn('groups', view())
        self.assertNotIn('group_people', view())
        with self.assertRaises(ServiceError) as refused:
            self.phone('POST', '/groups', {'name': 'Second', 'members': [BEN]})
        self.assertEqual(refused.exception.status, 409)
        # The operator of the Mac still lists them and makes one, and the chat is back when the switch is on.
        tool = self.service.team_request('GET', BASE + '/groups', {})
        self.assertEqual([group['id'] for group in tool['groups']], [made['id']])
        self.service.team_request('POST', BASE + '/groups', {'name': 'Ops', 'creator': 'Ann', 'members': ['Ben']})
        self.tool('PUT', {'features': {'group_chats': True}})
        self.assertIn(made['id'], [group['id'] for group in view()['groups']])
        self.phone('POST', f'/groups/{made["id"]}/messages', {'text': 'Still here.'})

    def test_chat_costs_off_answers_a_phone_as_a_mac_without_the_usage_route(self):
        made = self.phone('POST', '/groups', {'name': 'Launch', 'members': [BEN]})['group']
        self.assertIn('turns', self.phone('GET', f'/groups/{made["id"]}/usage'))
        self.tool('PUT', {'features': {'chat_costs': False}})
        for path in (f'/groups/{made["id"]}/usage', f'/directs/{"d" * 64}/usage'):
            with self.assertRaises(ServiceError) as refused:
                self.phone('GET', path)
            self.assertEqual((refused.exception.status, str(refused.exception)), (404, COSTS_OFF), path)
        # The other routes of the chat answer as before.
        self.phone('GET', f'/groups/{made["id"]}/messages')

    def test_release_log_is_a_switch_that_only_the_agent_reads(self):
        self.assertTrue(self.tool('GET')['settings']['features']['release_log'])
        got = self.tool('PUT', {'features': {'release_log': False}})
        self.assertFalse(got['settings']['features']['release_log'])
        self.assertFalse(self.phone('GET', '/settings')['settings']['features']['release_log'])
        # The routes of a phone answer as before: the agent leaves the log off the Product page.
        self.assertIn('turns', self.phone('GET', f'/groups/{self.phone("POST", "/groups", {"name": "Log", "members": [BEN]})["group"]["id"]}/usage'))

    def test_a_change_tells_the_phones_of_the_space(self):
        with self.service._phones_changes:
            before = self.service._phones_cursor(ROOM, ANN)
        self.tool('GET')
        with self.service._phones_changes:
            self.assertEqual(self.service._phones_cursor(ROOM, ANN), before)
        self.tool('PUT', {'features': {'group_chats': False}})
        with self.service._phones_changes:
            self.assertGreater(self.service._phones_cursor(ROOM, ANN), before)


if __name__ == '__main__':
    unittest.main()
