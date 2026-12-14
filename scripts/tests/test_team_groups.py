"""The group chats of the phone members of a space (backend/coconut/team_groups.py)."""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402
from coconut.team_groups import PUSH_MARK  # noqa: E402
from coconut.team_phone_push import Place  # noqa: E402
from coconut.team_turns import chat_id, parse_chat  # noqa: E402

ROOM, MAC, SHARE = 'a' * 64, 'b' * 64, 'c' * 32
ANN, BEN, CAT, DAN = '1' * 64, '2' * 64, '3' * 64, '4' * 64
AGENT = f't-{ROOM}-{SHARE}'
BASE = f'/v1/team/rooms/{ROOM}/groups'


class TeamGroups(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        db = self.service.db
        with self.service.transaction():
            db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile, created_at)
                VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            for member, name in ((ANN, 'Ann'), (BEN, 'Ben'), (CAT, 'Cat'), (DAN, 'Dan')):
                db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, ?, '')",
                           (ROOM, member, name))
            db.execute('INSERT INTO bots (id, data) VALUES (?, ?)',
                       ('agent1', json.dumps({'id': 'agent1', 'name': 'Juno', 'chat': True, 'home': self.root + '/home'})))
            db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)', (ROOM, 'agent1', SHARE))
            db.execute("INSERT INTO team_names (room, entry, member, kind, name) VALUES (?, ?, ?, 'bot', 'Juno')",
                       (ROOM, SHARE, MAC))
        # No turn runs in a test: the triggers stay in the queue, and no notification waits.
        self.pushed = []
        self.service._push_later = lambda delay, *item: self.pushed.append(item)

    def ask(self, member, method, path='', data=None, repeat=''):
        return self.service.phone_request(method, BASE + path, data or {}, (ROOM, member), repeat)

    def make(self, agent=AGENT, members=(BEN, CAT), name='DevOps'):
        return self.ask(ANN, 'POST', '', {'name': name, 'members': list(members), 'agent': agent})['group']

    def triggers(self):
        return self.service.db.execute('SELECT bot, entry FROM team_triggers').fetchall()

    def test_a_group_has_its_chosen_members_and_only_they_see_it(self):
        group = self.make()
        self.assertEqual([m['name'] for m in group['members']], ['Ann', 'Ben', 'Cat'])
        self.assertEqual((group['agent'], group['agent_name'], group['mine']), (AGENT, 'Juno', True))
        self.assertEqual([g['id'] for g in self.ask(BEN, 'GET')['groups']], [group['id']])
        self.assertFalse(self.ask(BEN, 'GET')['groups'][0]['mine'])
        self.assertEqual(self.ask(DAN, 'GET')['groups'], [])
        with self.assertRaises(ServiceError) as refused:
            self.ask(DAN, 'GET', f'/{group["id"]}/messages')
        self.assertEqual(refused.exception.status, 404)
        rooms = self.service.phone_request('GET', '/v1/team/rooms', {}, (ROOM, CAT))['rooms'][0]
        self.assertEqual([g['name'] for g in rooms['groups']], ['DevOps'])
        self.assertEqual([p['name'] for p in rooms['group_people']], ['Ann', 'Ben', 'Dan'])
        self.assertEqual((rooms['member'], rooms['member_name']), (CAT, 'Cat'))

    def test_the_operator_of_the_mac_makes_a_group_for_a_member_by_names(self):
        made = self.service.team_request('POST', BASE, {'name': 'Design', 'creator': 'Ann', 'members': ['Ben']})['group']
        self.assertEqual((made['creator'], made['agent']), (ANN, None))
        self.assertEqual([m['name'] for m in made['members']], ['Ann', 'Ben'])
        with_agent = self.service.team_request(
            'POST', BASE, {'name': 'DevOps', 'creator': ANN, 'members': [CAT], 'agent': 'Juno'})['group']
        self.assertEqual(with_agent['agent'], AGENT)
        self.assertEqual(sorted(g['name'] for g in self.ask(ANN, 'GET')['groups']), ['Design', 'DevOps'])
        self.assertTrue(self.ask(ANN, 'GET')['groups'][0]['mine'])
        listed = self.service.team_request('GET', BASE, {})
        self.assertEqual(sorted(g['name'] for g in listed['groups']), ['Design', 'DevOps'])
        self.assertEqual([p['name'] for p in listed['people']], ['Ann', 'Ben', 'Cat', 'Dan'])
        for bad in ({'name': 'X', 'creator': 'Nobody', 'members': ['Ben']},
                    {'name': 'X', 'creator': 'Ann', 'members': ['Nobody']},
                    {'name': 'X', 'creator': 'Ann', 'members': 'Ben'},
                    {'name': 'X', 'creator': 'Ann', 'members': ['Ben'], 'agent': ['Juno']}):
            with self.assertRaises(ServiceError):
                self.service.team_request('POST', BASE, bad)
        self.assertEqual(len(self.service.team_request('GET', BASE, {})['groups']), 2)

    def tool(self, method, part, body):
        return self.service.team_request(method, f'/v1/team/rooms/{ROOM}/{part}', body)

    def test_the_operator_adds_and_removes_members_of_a_group_chat(self):
        group = self.make(members=(BEN,))
        self.ask(ANN, 'POST', f'/{group["id"]}/messages', {'text': 'Before Cat came.'})
        got = self.tool('PATCH', 'groups', {'chat': 'DevOps', 'add': ['Cat', BEN]})
        self.assertEqual(([m['name'] for m in got['group']['members']], got['added'], got['removed']),
                         (['Ann', 'Ben', 'Cat'], [CAT], []))
        # A new member sees the older messages, read.
        seen = self.ask(CAT, 'GET')['groups'][0]
        self.assertEqual((seen['unread'], seen['last_message']['text']), (0, 'Before Cat came.'))
        # The member who made the chat goes: the one who is in it the longest takes that place.
        got = self.tool('PATCH', 'groups', {'chat': group['id'], 'remove': ['Ann'], 'add': ['Dan']})
        self.assertEqual(([m['name'] for m in got['group']['members']], got['group']['creator']), (['Ben', 'Cat', 'Dan'], BEN))
        self.assertEqual(self.ask(ANN, 'GET')['groups'], [])
        self.assertTrue(self.ask(BEN, 'GET')['groups'][0]['mine'])
        # A refusal changes nothing: nobody of that name, a member who is not in the chat, a chat of no such name,
        # and the last member, whose chat would go with its messages.
        for body, status in (({'chat': 'DevOps', 'add': ['Zed']}, 409), ({'chat': 'DevOps', 'remove': ['Ann']}, 409),
                             ({'chat': 'Nope', 'add': ['Ann']}, 409), ({'chat': 'DevOps'}, 400),
                             ({'chat': 'DevOps', 'add': ['Ann'], 'remove': ['Ann']}, 400),
                             ({'chat': 'DevOps', 'remove': ['Ben', 'Cat', 'Dan']}, 409)):
            with self.assertRaises(ServiceError) as refused:
                self.tool('PATCH', 'groups', body)
            self.assertEqual(refused.exception.status, status, body)
        self.assertEqual([m['name'] for m in self.ask(BEN, 'GET')['groups'][0]['members']], ['Ben', 'Cat', 'Dan'])
        self.assertEqual(len(self.ask(BEN, 'GET', f'/{group["id"]}/messages')['messages']), 1)

    def test_the_operator_sends_a_message_of_the_agent_and_never_one_of_a_member(self):
        group = self.make(members=(BEN,))
        plain = self.make(agent=None, members=(BEN,), name='People only')
        sent = self.tool('POST', 'sends', {'chat': 'DevOps', 'agent': 'Juno', 'text': 'The deploy is done.'})
        self.assertEqual((sent['sent'], sent['agent'], sent['group']), (True, 'Juno', group['id']))
        message = self.ask(BEN, 'GET', f'/{group["id"]}/messages')['messages'][0]
        self.assertEqual((message['text'], message['writer'], message['writer_name']), ('The deploy is done.', None, 'Juno'))
        # A message outside a turn starts no turn.
        self.assertEqual(self.triggers(), [])
        # A group chat shows the messages of its own agent only, and a body names no member as the writer.
        for body, status in (({'chat': plain['id'], 'agent': 'Juno', 'text': 'Hello.'}, 409),
                             ({'chat': 'DevOps', 'agent': 'Nobody', 'text': 'Hello.'}, 409),
                             ({'chat': 'DevOps', 'agent': 'Juno', 'text': ' '}, 400),
                             ({'agent': 'Juno', 'text': 'Hello.'}, 400),
                             ({'chat': 'DevOps', 'member': 'Ann', 'agent': 'Juno', 'text': 'Hello.'}, 400)):
            with self.assertRaises(ServiceError) as refused:
                self.tool('POST', 'sends', body)
            self.assertEqual(refused.exception.status, status, body)
        self.assertEqual(len(self.ask(BEN, 'GET', f'/{group["id"]}/messages')['messages']), 1)
        self.assertEqual(self.ask(BEN, 'GET', f'/{plain["id"]}/messages')['messages'], [])
        # The route of the chat of people of before is still gone for an older tool.
        with self.assertRaises(ServiceError) as refused:
            self.tool('POST', 'messages', {'text': 'To everybody.'})
        self.assertEqual(refused.exception.status, 410)

    def test_a_group_needs_a_name_and_members_of_the_space(self):
        for body, status in (({'name': ' ', 'members': [BEN]}, 400), ({'name': 'A', 'members': []}, 400),
                             ({'name': 'A', 'members': ['9' * 64]}, 409),
                             ({'name': 'A', 'members': [BEN], 'agent': f't-{ROOM}-{"d" * 32}'}, 404)):
            with self.assertRaises(ServiceError) as refused:
                self.ask(ANN, 'POST', '', body)
            self.assertEqual(refused.exception.status, status, body)

    def test_each_member_reads_one_list_that_names_each_writer(self):
        group = self.make(agent=None)['id']
        sent = self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Deploy at five.'})['message']
        self.ask(BEN, 'POST', f'/{group}/messages', {'text': 'Fine.', 'reply_to': sent['id']})
        messages = self.ask(CAT, 'GET', f'/{group}/messages')['messages']
        self.assertEqual([(m['writer_name'], m['this_mac'], m['text']) for m in messages],
                         [('Ben', False, 'Fine.'), ('Ann', False, 'Deploy at five.')])
        self.assertEqual(messages[0]['reply']['writer_name'], 'Ann')
        self.assertTrue(self.ask(BEN, 'GET', f'/{group}/messages')['messages'][0]['this_mac'])
        # No agent: no turn. Each member but the writer gets a notification.
        self.assertEqual(self.triggers(), [])
        self.assertEqual(sorted((item[1], item[2]) for item in self.pushed if item[3] == sent['id']),
                         [(BEN, PUSH_MARK + group), (CAT, PUSH_MARK + group)])

    def test_the_read_position_and_the_unread_count_are_of_each_member(self):
        group = self.make(agent=None)['id']
        first = self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'One.'})['message']['first']
        self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Two.'})
        unread = lambda member: self.ask(member, 'GET', f'/{group}')['group']['unread']
        self.assertEqual((unread(ANN), unread(BEN), unread(CAT)), (0, 2, 2))
        self.assertEqual(self.ask(BEN, 'POST', f'/{group}/read', {'first': first})['unread'], 1)
        self.assertEqual((unread(BEN), unread(CAT)), (1, 2))
        # A notification of a message that the member read does not go out.
        with self.service.lock:
            item = lambda member, entry: self.service._push_item(ROOM, member, PUSH_MARK + group, entry)
            entries = [m['id'] for m in self.ask(ANN, 'GET', f'/{group}/messages')['messages']]
            self.assertIsNone(item(BEN, entries[1]))
            alert = item(BEN, entries[0])
        self.assertEqual((alert['alert']['title'], alert['alert']['body'], alert['chat']),
                         ('DevOps', 'Ann: Two.', f'dm-g-{ROOM}-{group}'))

    def test_group_message_uses_the_android_phones_sealed_route(self):
        relay = self.service._push_relay = Mock(configured=True)
        relay.configuration.return_value = {'configured': True}
        relay.send.return_value = (410, 'Unregistered')
        route = dict(route_id='a' * 64, send_token='b' * 64, public_key=base64.b64encode(bytes(32)).decode())
        token = 'aB-_' * 12 + ':XYZ'
        phone = Place((ROOM, BEN))
        phone.device = 'android'
        with self.service.transaction():
            self.service.db.execute("INSERT INTO devices(id,name,token_hash,created_at,member) VALUES (?,?,?,'',?)",
                                    (phone.device, 'Phone', 'test', BEN))
        self.assertTrue(self.service.phone_request('GET', '/v1/push/config', {}, phone)['fcm'])
        data = dict(token=token, environment='fcm', enabled=True, relay=route)
        for bad in [dict(data, relay=None), dict(data, token=token + '\n'), dict(data, environment='production')]:
            with self.assertRaises(ServiceError):
                self.service.phone_request('PUT', '/v1/device/push', bad, phone)
        self.service.phone_request('PUT', '/v1/device/push', data, phone)
        other = dict(route, route_id='c' * 64, send_token='d' * 64)
        self.service._push_register('other', dict(data, token=token.lower(), relay=other))
        self.service._push_register('apple', dict(token='AB' * 32, environment='production', enabled=True))
        tokens = dict(self.service.db.execute('SELECT device_id, token FROM push_devices'))
        self.assertEqual(tokens, {'android': token, 'other': token.lower(), 'apple': 'ab' * 32})
        group = self.make(agent=None)['id']
        sent = self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Ready.'})['message']
        self.service._push_send(ROOM, BEN, PUSH_MARK + group, sent['id'], None, 0)
        key, payload, _, _ = relay.seal.call_args.args
        self.assertEqual(key, route['public_key'])
        self.assertEqual(payload['coconut']['device_id'], phone.device)
        self.assertIn('Ready.', payload['aps']['alert']['body'])
        self.assertEqual(relay.send.call_args.args[:2], (route, relay.seal.return_value))
        self.assertEqual(self.service._push_path(phone.device), {})
        self.assertTrue(self.service._push_path('other')['route'])

    def test_a_message_with_an_agent_starts_one_turn_in_the_session_of_the_group(self):
        group = self.make()['id']
        sent = self.ask(BEN, 'POST', f'/{group}/messages', {'text': 'Is the deploy green?'})['message']
        self.assertEqual(self.triggers(), [('agent1', sent['id'])])
        with self.service.lock:
            self.assertEqual(self.service.team_store.waiting(), [(ROOM, 'agent1', PUSH_MARK + group)])
        turn = self.service._team_take(ROOM, 'agent1', PUSH_MARK + group)
        self.assertEqual(turn['text'], 'Ben: Is the deploy green?')
        self.assertEqual((turn['direct'], turn['group'], turn['team']['member']), (group, group, BEN))
        self.assertEqual(chat_id(ROOM, 'agent1', turn['direct'], turn['thread'], turn['group']),
                         f'agent1:team:{ROOM}:group:{group}')
        self.assertEqual(parse_chat(f'agent1:team:{ROOM}:group:{group}'), (ROOM, 'agent1', None, group, None))
        rules = turn['team']['rules']
        # Only the folder of the writer, and the others read the reply.
        self.assertIn(f'members/{BEN}', rules)
        self.assertNotIn(ANN, rules)
        self.assertIn('Its members are: Ann, Ben, Cat, Juno.', rules)
        self.assertIn('The other members of this chat read your reply', rules)
        # The reply of the agent goes to each member, and names the agent.
        self.assertEqual(self.service._team_say(ROOM, 'agent1', sent['id'], 0, 'Yes.', direct=group), 'said')
        self.assertEqual(self.service._team_say(ROOM, 'agent1', sent['id'], 0, 'Yes.', direct=group), 'said')
        messages = self.ask(CAT, 'GET', f'/{group}/messages')['messages']
        self.assertEqual([(m['writer'], m['writer_name'], m['text']) for m in messages],
                         [(None, 'Juno', 'Yes.'), (BEN, 'Ben', 'Is the deploy green?')])
        # A send of the harness outside a turn goes into the chat too.
        answer = self.service.gateway_message({'home': self.root + '/home', 'kind': 'send', 'text': 'Done.',
                                               'chat_id': f'agent1:team:{ROOM}:group:{group}', 'message_id': 'm1'})
        self.assertEqual(answer, {'recorded': True})
        self.assertEqual(self.ask(ANN, 'GET', f'/{group}')['group']['last_message']['text'], 'Done.')

    def test_a_direct_chat_still_takes_its_turn(self):
        direct = f'/v1/team/rooms/{ROOM}/directs/{AGENT}/messages'
        sent = self.service.phone_request('POST', direct, {'text': 'Hello.'}, (ROOM, ANN))['message']
        with self.service.lock:
            self.assertEqual(self.service.team_store.waiting(), [(ROOM, 'agent1', f'direct:{ANN}:')])
        turn = self.service._team_take(ROOM, 'agent1', f'direct:{ANN}:')
        self.assertEqual((turn['entry'], turn['direct'], turn.get('group')), (sent['id'], ANN, None))

    def test_only_the_creator_changes_the_name_and_the_members(self):
        group = self.make(agent=None)['id']
        with self.assertRaises(ServiceError) as refused:
            self.ask(BEN, 'PATCH', f'/{group}', {'name': 'Ops'})
        self.assertEqual(refused.exception.status, 403)
        self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'One.'})
        changed = self.ask(ANN, 'PATCH', f'/{group}', {'name': 'Ops', 'members': [BEN, DAN]})['group']
        self.assertEqual((changed['name'], [m['name'] for m in changed['members']]), ('Ops', ['Ann', 'Ben', 'Dan']))
        # The removed member no longer sees the chat, and the new member starts with it read.
        self.assertEqual(self.ask(CAT, 'GET')['groups'], [])
        with self.assertRaises(ServiceError):
            self.ask(CAT, 'POST', f'/{group}/messages', {'text': 'Still here?'})
        self.assertEqual(self.ask(DAN, 'GET')['groups'][0]['unread'], 0)

    def test_a_member_leaves_and_the_last_one_ends_the_chat(self):
        group = self.make(agent=None, members=(BEN,))['id']
        self.ask(ANN, 'POST', f'/{group}/leave')
        self.assertEqual(self.ask(ANN, 'GET')['groups'], [])
        self.assertTrue(self.ask(BEN, 'GET')['groups'][0]['mine'])
        self.ask(BEN, 'POST', f'/{group}/leave')
        self.assertEqual(self.service.db.execute('SELECT COUNT(*) FROM team_groups').fetchone()[0], 0)

    def test_a_reaction_shows_to_each_member(self):
        group = self.make(agent=None)['id']
        sent = self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Shipped.'})['message']
        self.ask(BEN, 'PUT', f'/{group}/messages/{sent["id"]}/reaction', {'emoji': '\U0001F44D'})
        seen = lambda member: self.ask(member, 'GET', f'/{group}/messages')['messages'][0]['reactions']
        self.assertEqual([(r['emoji'], r['mine']) for r in seen(BEN)], [('\U0001F44D', True)])
        self.assertEqual([(r['emoji'], r['mine']) for r in seen(CAT)], [('\U0001F44D', False)])

    def test_a_send_again_with_one_key_writes_one_message(self):
        group = self.make(agent=None)['id']
        key = '00000000-0000-4000-8000-000000000001'
        first = self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Once.'}, key)['message']
        self.assertEqual(self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Once.'}, key)['message']['id'], first['id'])
        self.assertEqual(len(self.ask(ANN, 'GET', f'/{group}/messages')['messages']), 1)
        with self.assertRaises(ServiceError) as refused:
            self.ask(ANN, 'POST', f'/{group}/messages', {'text': 'Twice.'}, key)
        self.assertEqual(refused.exception.status, 409)


if __name__ == '__main__':
    unittest.main()
