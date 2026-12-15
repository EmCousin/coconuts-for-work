"""What each member of a space chose (backend/coconut/member_prefs.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402

ROOM, MAC, ANN, BEN, CAT = 'a' * 64, 'b' * 64, '1' * 64, '2' * 64, '3' * 64
BASE = f'/v1/team/rooms/{ROOM}'
QUEUE = {'kind': 'page', 'name': 'Queue', 'symbol': '', 'key': 'support'}
DESK = {'id': 'desk', 'name': 'Support desk', 'oneBar': False, 'tabs': [QUEUE, {'kind': 'chat', 'name': 'Chat', 'symbol': ''}]}
BAR = {'id': 'one-bar', 'name': 'One bar', 'oneBar': True, 'tabs': []}


class Prefs(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        with self.service.transaction():
            self.service.db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile,
                created_at) VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            for member, name in ((BEN, 'Ben'), (ANN, 'Ann'), (CAT, 'Cat')):
                self.service.db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, ?, '')",
                                        (ROOM, member, name))
            self.service.db.execute('INSERT INTO bots (id, data) VALUES (?, ?)', ('agent1', json.dumps(
                {'id': 'agent1', 'name': 'Juno', 'folder': self.root + '/agent-folder', 'created_at': '', 'rank': 1})))
            self.service.db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)',
                                    (ROOM, 'agent1', 'e' * 64))
        self.service.team_request('PUT', BASE + '/settings', {'layouts': [DESK, BAR, dict(DESK, id='other', name='Other')]})

    def own(self, member, value):
        path = Path(self.root) / 'members' / member / 'layout.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))

    def prefs(self, **query):
        return self.service.team_request('GET', BASE + '/prefs', query)

    def test_each_member_with_the_layout_and_whether_it_is_a_choice(self):
        self.own(ANN, {'layout': 'other', 'text': 'bigger', 'colors': {'chat-1': 'blue', 'chat-2': 'red'},
                       'pins': ['plan', 7], 'tabs': [{'name': 'Mine', 'symbol': '', 'key': 'mine'}]})
        self.own(BEN, {'version': 2, 'oneBar': True})
        self.service.phone_request('PUT', '/v1/settings/notifications', {'agents': 'urgent'}, (ROOM, BEN))
        got = self.prefs()
        self.assertEqual((got['room'], got['default'], [layout['id'] for layout in got['layouts']]),
                         (ROOM, 'desk', ['desk', 'one-bar', 'other']))
        ann, ben, cat = got['members']
        self.assertEqual([member['name'] for member in got['members']], ['Ann', 'Ben', 'Cat'])
        self.assertEqual(ann, {'member': ANN, 'name': 'Ann', 'layout': {'id': 'other', 'name': 'Other', 'by': 'choice'},
                               'text': {'value': 'bigger', 'by': 'choice'}, 'colors': 1, 'pins': ['plan'],
                               'notifications': {'paused_until': None, 'agents': 'all', 'by': 'default'},
                               'unread': ['tabs']})
        # The one bar of before the layouts decides the layout of Ben, so it is not unread.
        self.assertEqual((ben['layout'], ben['unread']), ({'id': 'one-bar', 'name': 'One bar', 'by': 'one_bar'}, []))
        self.assertEqual(ben['notifications'], {'paused_until': None, 'agents': 'urgent', 'by': 'choice'})
        # Cat chose nothing.
        self.assertEqual((cat['layout'], cat['text'], cat['colors'], cat['pins'], cat['unread']),
                         ({'id': 'desk', 'name': 'Support desk', 'by': 'default'},
                          {'value': 'normal', 'by': 'default'}, 0, [], []))
        # Nothing of a chat is in the answer: only preferences.
        self.assertNotIn('chat-1', json.dumps(got))

    def test_a_layout_that_the_space_removed_is_no_choice(self):
        self.own(ANN, {'layout': 'other', 'version': 2, 'oneBar': True})
        self.service.team_request('PUT', BASE + '/settings', {'layouts': [DESK, BAR]})
        ann = self.prefs(member='Ann')['members'][0]
        self.assertEqual((ann['layout'], ann['unread']), ({'id': 'desk', 'name': 'Support desk', 'by': 'default'}, ['oneBar']))

    def test_one_member_by_name_or_id_and_no_other_value(self):
        self.assertEqual([member['member'] for member in self.prefs(member='Ben')['members']], [BEN])
        self.assertEqual([member['name'] for member in self.prefs(member=CAT)['members']], ['Cat'])
        with self.assertRaises(ServiceError) as refused:
            self.prefs(member='Nobody')
        self.assertEqual(refused.exception.status, 409)
        with self.assertRaises(ServiceError) as refused:
            self.service.team_request('GET', f'/v1/team/rooms/{"c" * 64}/prefs', {})
        self.assertEqual(refused.exception.status, 404)

    def test_the_operator_places_a_member_on_a_layout_and_the_member_can_still_choose(self):
        self.own(ANN, {'text': 'bigger', 'pins': ['plan'], 'layout': 'desk'})
        told = []
        self.service._phones_tell = lambda member=None, room=None: told.append(member)
        got = self.service.team_request('PUT', BASE + '/prefs', {'member': 'Ann', 'layout': 'other'})
        self.assertEqual([(row['name'], row['layout']) for row in got['members']],
                         [('Ann', {'id': 'other', 'name': 'Other', 'by': 'company'})])
        self.assertEqual(told, [ANN])
        file = Path(self.root) / 'members' / ANN / 'layout.json'
        self.assertEqual(json.loads(file.read_text()), {'text': 'bigger', 'pins': ['plan'], 'layout': 'other', 'placed': 'other'})
        self.assertEqual(self.prefs(member=BEN)['members'][0]['layout']['by'], 'default')
        # The phone of the member reads it, and a choice of the member after it is a choice.
        seen = self.service.phone_request('GET', '/v1/arrangement', {}, (ROOM, ANN))
        self.assertEqual((seen['space']['layout'], seen['space']['by']), ('other', 'company'))
        self.service.phone_request('PUT', '/v1/arrangement', {'arrangement': dict(seen['arrangement'], layout='desk')},
                                   (ROOM, ANN), '11111111-1111-4111-8111-111111111111')
        self.assertEqual(self.prefs(member=ANN)['members'][0]['layout'], {'id': 'desk', 'name': 'Support desk', 'by': 'choice'})
        # null puts the member back on the default of the company, and the other fields stay.
        got = self.service.team_request('PUT', BASE + '/prefs', {'member': ANN, 'layout': None})
        self.assertEqual(got['members'][0]['layout'], {'id': 'desk', 'name': 'Support desk', 'by': 'default'})
        self.assertEqual(json.loads(file.read_text()), {'text': 'bigger', 'pins': ['plan']})
        # A refusal changes nothing: a layout that the company does not have, a name of nobody, a wrong body.
        for body, status in (({'member': 'Ann', 'layout': 'mine'}, 400), ({'member': 'Zed', 'layout': 'desk'}, 409),
                             ({'member': 'Ann'}, 400), ({'member': None, 'layout': 'other'}, 400), ({'member': 'Ann', 'layout': 'desk', 'text': 'bigger'}, 400)):
            with self.assertRaises(ServiceError) as refused:
                self.service.team_request('PUT', BASE + '/prefs', body)
            self.assertEqual(refused.exception.status, status, body)
        self.assertEqual(json.loads(file.read_text()), {'text': 'bigger', 'pins': ['plan']})
        # A phone places nobody.
        with self.assertRaises(ServiceError):
            self.service.phone_request('PUT', BASE + '/prefs', {'member': BEN, 'layout': 'other'}, (ROOM, ANN), '22222222-2222-4222-8222-222222222222')
        self.assertEqual(self.prefs(member=BEN)['members'][0]['layout']['by'], 'default')

    def test_each_member_of_the_space_reads_it_and_a_read_writes_nothing(self):
        self.own(BEN, {'layout': 'other', 'pins': ['plan', 'gone', 'support', 'plan'], 'colors': {'chat-1': 'blue'}})
        # The pages that the company shows. A key of a page that is gone pins nothing, as in a view of the member.
        self.service._phone_library = lambda space, member: {'documents': [{'key': 'plan'}, {'key': 'support'}]}
        self.service.phone_request('PUT', '/v1/settings/notifications', {'agents': 'urgent'}, (ROOM, BEN))
        got = self.service.phone_request('GET', BASE + '/prefs', {'member': 'Cat'}, (ROOM, ANN))
        # What a member sees, with the pins, which a view of the member shows too. The notifications are a person's
        # own quiet hours, and only the operator reads them (the owner's call, 2026-12-14).
        self.assertEqual([sorted(member) for member in got['members']], [['layout', 'member', 'name', 'pins', 'text']] * 3)
        self.assertEqual([member['pins'] for member in got['members']], [[], ['plan', 'support'], []])
        for word in ('notifications', 'paused_until', 'urgent', 'colors', 'chat-1'):
            self.assertNotIn(word, json.dumps(got))
        operator = self.prefs(member=BEN)['members'][0]
        self.assertEqual((operator['notifications']['agents'], operator['pins']), ('urgent', ['plan', 'gone', 'support', 'plan']))
        self.assertEqual([member['layout'] for member in got['members']],
                         [member['layout'] for member in self.prefs()['members']])
        self.assertEqual(got['layouts'], self.prefs()['layouts'])
        before = sorted(str(path) for path in Path(self.root).rglob('*.json'))
        self.prefs()
        self.assertEqual(sorted(str(path) for path in Path(self.root).rglob('*.json')), before)
        # A phone of another space reads nothing of this one, and a phone writes nothing here.
        with self.assertRaises(ServiceError) as refused:
            self.service.phone_request('GET', BASE + '/prefs', {}, ('c' * 64, 'd' * 64))
        self.assertEqual(refused.exception.status, 403)
        for method in ('PUT', 'POST', 'DELETE'):
            with self.assertRaises(ServiceError) as refused:
                self.service.phone_request(method, BASE + '/prefs', {}, (ROOM, ANN))
            self.assertGreaterEqual(refused.exception.status, 400, method)

    def test_a_phone_reads_that_the_company_placed_a_member(self):
        """The operator may place a member (the owner's call, 2026-12-14), and each reader learns who set the layout:
        `by` is `company` for the operator, for the phone of each member and in a view. A phone names no version on
        these routes, so an app from before the value gets it too, and the new app words it."""
        self.service.team_request('PUT', BASE + '/prefs', {'member': BEN, 'layout': 'other'})
        for query in ({}, {'knows': 'company'}, {'version': '1'}):
            got = self.service.phone_request('GET', BASE + '/prefs', query, (ROOM, ANN))
            self.assertEqual({row['name']: row['layout']['by'] for row in got['members']},
                             {'Ann': 'default', 'Ben': 'company', 'Cat': 'default'}, query)
        self.service.phone_request('POST', BASE + '/view-as', {'member': BEN}, (ROOM, ANN))
        view = self.service.phone_request('GET', f'{BASE}/view-as/{BEN}', {}, (ROOM, ANN))
        self.assertEqual(view['layout']['by'], 'company')


if __name__ == '__main__':
    unittest.main()
