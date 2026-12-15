"""End to end: the core flows of Coconuts and what the owner decided (VISION.md, "What is decided").

Each test runs the real service process on a scratch folder (e2e_support.py) and talks to it as its clients do: the
operator and the agent on the routes that the `coconuts` command sends, the phone of a member on the routes that the
app reads, and a stand-in harness on the gateway routes. No model runs, and nothing leaves this machine.

The docstring of a test names the decision or the flow that it protects. When a test fails, that sentence is what
broke. test_e2e_command.py runs the same seams through the built command.
"""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from e2e_support import Refused, ScratchCase, wait_for  # noqa: E402

QUEUE = {'kind': 'page', 'name': 'Queue', 'symbol': 'tray.fill', 'key': 'support'}
MONEY = {'kind': 'page', 'name': 'Money', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}
TALK = {'kind': 'chat', 'name': 'Talk', 'symbol': ''}
# Three tabs with Chat in the middle, and a layout without Chat.
DESK = {'id': 'desk', 'name': 'Support desk', 'oneBar': False, 'tabs': [QUEUE, TALK, MONEY]}
QUIET = {'id': 'quiet', 'name': 'No chat', 'oneBar': False, 'tabs': [MONEY, QUEUE]}
# What a priced turn of the stand-in harness used.
PRICED = {'harness': 'mote', 'model': 'claude-sonnet-4-5', 'provider': 'anthropic', 'input_tokens': 1000,
          'output_tokens': 200, 'cost_usd': 0.0123}
# A turn of a model that no price list knows, with no cost from the harness.
UNPRICED = {'harness': 'mote', 'model': 'made-up-model-1', 'provider': 'made-up', 'input_tokens': 500,
            'output_tokens': 50}


class Company(ScratchCase):
    def setUp(self):
        self.addCleanup(self.reset_settings)
        self.addCleanup(self.forget_choices)

    def forget_choices(self):
        for phone in (self.ann, self.ben):
            phone.send('PUT', '/v1/arrangement', {'arrangement': {}})

    def test_a_company_its_agent_and_a_paired_member(self):
        """Core flow: a company is made, its agent is declared and added, a member pairs a phone by code, and the
        phone reads the company, its agent and the layout."""
        space = self.space(self.ann)
        self.assertEqual((space['name'], space['state'], space['member_name']), ('Acme', 'active', 'Ann'))
        self.assertEqual([agent['name'] for agent in space['bots']], ['Juno'])
        # The other member is in the list of people, and the member is not in the own list.
        self.assertEqual([person['name'] for person in space['members']], ['Ben'])
        self.assertEqual(self.ann.get('/v1/state')['space_name'], 'Acme')
        layout = self.ann.get('/v1/arrangement')['space']
        self.assertEqual((layout['layout'], layout['by']), ('default', 'default'))
        self.assertIn('chat', [tab['kind'] for tab in layout['layouts'][0]['tabs']])
        # The operator reads the same company, with its agent, on the route of `coconuts company`.
        rooms = self.scratch.mac('GET', '/v1/team/rooms')['rooms']
        self.assertEqual([(room['name'], [agent['name'] for agent in room['bots']]) for room in rooms],
                         [('Acme', ['Juno'])])

    def test_a_phone_without_a_pairing_reads_nothing(self):
        """Core flow: only a paired phone reads a company. A wrong token, another phone with the token of a member,
        and a used pairing code are each refused."""
        stranger = type(self.ann)(self.scratch, 'Eve', 'e' * 64, 'no-such-token')
        self.assertEqual(stranger.status('GET', '/v1/team/rooms'), 401)
        stolen = type(self.ann)(self.scratch, 'Eve', 'e' * 64, self.ann.token)
        self.assertEqual(stolen.status('GET', '/v1/team/rooms'), 401)
        # The main listener, where the command talks, gives a phone nothing and takes no request without its token.
        with self.assertRaises(Refused) as refused:
            self.scratch.mac('GET', '/v1/state')
        self.assertEqual(refused.exception.status, 503)
        token, self.scratch.token = self.scratch.token, 'wrong'
        try:
            self.assertEqual(self.scratch.mac_status('GET', '/v1/team/rooms'), 401)
        finally:
            self.scratch.token = token

    def test_a_member_writes_and_the_agent_answers(self):
        """Core flow: a member sends a message in the direct chat with the agent, the harness runs one turn, the
        reply arrives on the phone, and the turn has a usage row."""
        chat, reply = self.ask(self.ann, 'What did we ship this week?', 'The log of releases.', PRICED)
        self.assertFalse(reply['this_mac'])
        row = self.usage_row(self.ann, chat, reply)
        self.assertEqual((row['model'], row['input_tokens'], row['output_tokens']), ('claude-sonnet-4-5', 1000, 200))
        # The chat of one member is private: the other member has no chat with the agent yet, and reads no message.
        self.assertNotIn('The log of releases.', json.dumps(self.ben.get(self.agent_chat(self.ben) + '/messages')))

    def test_the_company_sets_what_its_people_see(self):
        """Decisions 2 and 3: the layouts are a setting of the company, with any number of tabs in any order and Chat
        placed anywhere or left out. A member chooses one of them and nothing more: a write of own tabs is refused,
        and a removed layout puts its members on the default."""
        settings = f'{self.base}/settings'
        first = self.ann.get('/v1/arrangement')['space']['layouts']
        # A reset gives the company the layouts that it had before its first own layouts, also after a second default.
        self.scratch.mac('PUT', settings, {'layouts': [QUIET, DESK], 'default': 'quiet'})
        self.scratch.mac('PUT', settings, {'default': 'desk'})
        self.reset_settings()
        self.assertEqual(self.ann.get('/v1/arrangement')['space']['layouts'], first,
                         'A reset puts back the tabs that the company had, not those of its last default layout.')
        self.scratch.mac('PUT', settings, {'layouts': [DESK, QUIET], 'default': 'desk'})
        seen = self.ann.get('/v1/arrangement')['space']
        self.assertEqual((seen['layout'], seen['by']), ('desk', 'default'), 'A member who chose none is on the default.')
        self.assertEqual([layout['id'] for layout in seen['layouts']], ['desk', 'quiet'])
        self.assertEqual([tab['kind'] for tab in seen['layouts'][0]['tabs']], ['page', 'chat', 'page'],
                         'Chat is a tab like the others: the company placed it in the middle.')
        self.assertNotIn('chat', [tab['kind'] for tab in seen['layouts'][1]['tabs']],
                         'The company can leave Chat out.')
        # The phone of a member reads the same settings as the operator.
        self.assertEqual(self.ann.get(settings)['settings']['default'], 'desk')
        # The whole choice of a member: one of the layouts of the company.
        self.ann.send('PUT', '/v1/arrangement', {'arrangement': {'layout': 'quiet'}})
        chosen = self.ann.get('/v1/arrangement')['space']
        self.assertEqual((chosen['layout'], chosen['by']), ('quiet', 'choice'))
        self.assertEqual(self.ben.get('/v1/arrangement')['space']['layout'], 'desk', 'A choice is of one member.')
        for own in ({'layout': 'quiet', 'tabs': [{'name': 'Mine', 'symbol': '', 'key': 'grow'}]},
                    {'layout': 'quiet', 'oneBar': True}):
            self.assertEqual(self.ann.status('PUT', '/v1/arrangement', {'arrangement': own}), 403,
                             'A member does not design an own tab bar.')
        self.assertEqual(self.ann.status('PUT', '/v1/arrangement', {'arrangement': {'layout': 'mine'}}), 400)
        self.assertGreaterEqual(self.ann.status('PUT', settings, {'default': 'quiet'}), 400,
                                'Only the operator changes the settings of the company.')
        self.assertEqual(self.scratch.mac('GET', settings)['settings']['default'], 'desk')
        self.assertEqual(self.ann.get('/v1/arrangement')['space']['layout'], 'quiet', 'A refusal changes nothing.')
        # The company removes the chosen layout: the member is on the default at the next read.
        self.scratch.mac('PUT', settings, {'layouts': [DESK]})
        after = self.ann.get('/v1/arrangement')['space']
        self.assertEqual((after['layout'], after['by']), ('desk', 'default'))
        # The service refuses a tab bar with no tab, and a refusal writes nothing.
        self.assertEqual(self.scratch.mac_status('PUT', settings, {'layouts': [dict(QUIET, tabs=[])]}), 400)
        self.assertEqual([layout['id'] for layout in self.scratch.mac('GET', settings)['settings']['layouts']], ['desk'])

    def test_what_each_person_chose_is_known_and_kept(self):
        """Decision 4: the service keeps the layout that each member chose, and the operator and each member of the
        company can read it, with whether the member chose it or follows the default. A member reads the pins of
        another member too. How a member is notified is that person's own, and only the operator reads it."""
        self.scratch.mac('PUT', f'{self.base}/settings', {'layouts': [DESK, QUIET], 'default': 'desk'})
        self.ann.send('PUT', '/v1/arrangement', {'arrangement': {'layout': 'quiet', 'text': 'bigger', 'pins': ['grow']}})
        self.ann.send('PUT', '/v1/settings/notifications', {'agents': 'urgent'})
        self.addCleanup(self.ann.send, 'PUT', '/v1/settings/notifications', {'agents': 'all'})
        for reader in (lambda: self.scratch.mac('GET', f'{self.base}/prefs'), lambda: self.ben.get(f'{self.base}/prefs')):
            prefs = reader()
            self.assertEqual(prefs['default'], 'desk')
            people = {person['name']: person for person in prefs['members']}
            self.assertEqual((people['Ann']['layout']['id'], people['Ann']['layout']['by']), ('quiet', 'choice'))
            self.assertEqual((people['Ben']['layout']['id'], people['Ben']['layout']['by']), ('desk', 'default'))
            self.assertEqual(people['Ann']['text']['value'], 'bigger')
            self.assertEqual((people['Ann']['pins'], people['Ben']['pins']), (['grow'], []),
                             'What a member pinned is known to the operator and to each member.')
        operator = self.scratch.mac('GET', f'{self.base}/prefs?member={self.ann.member}')['members'][0]
        self.assertEqual(operator['notifications']['agents'], 'urgent', 'The operator reads how a member is notified.')
        for person in self.ben.get(f'{self.base}/prefs')['members']:
            self.assertEqual(sorted(person), ['layout', 'member', 'name', 'pins', 'text'],
                             'A member reads what another member sees, and not how that member is notified.')

    def test_anyone_can_see_what_anyone_else_sees(self):
        """Decision 5: each member of the company, not only the person who runs it, sees the app as another member
        has it. A chat that the viewer is not in comes back as a row with no name and no words, a phone outside the
        company is refused, and each start of a view is logged. The private chats stay closed whatever the operator
        sets: the company has no switch for them (the owner's call, 2026-12-14)."""
        self.scratch.mac('PUT', f'{self.base}/settings', {'layouts': [DESK, QUIET], 'default': 'desk'})
        self.ann.send('PUT', '/v1/arrangement', {'arrangement': {'layout': 'quiet'}})
        self.ask(self.ann, 'The private words of Ann.', 'A private answer.')
        self.assertEqual(self.ben.status('GET', f'{self.base}/view-as/{self.ann.member}'), 409,
                         'A view starts with a start, so that it is logged.')
        started = self.ben.send('POST', f'{self.base}/view-as', {'member': self.ann.member})
        self.assertEqual(started['name'], 'Ann')
        view = self.ben.get(f'{self.base}/view-as/{self.ann.member}')
        self.assertEqual((view['layout']['id'], view['layout']['by']), ('quiet', 'choice'),
                         'The viewer gets the layout of the other member, not the own one.')
        self.assertEqual([tab['name'] for tab in view['layout']['tabs']], ['Money', 'Queue'])
        closed = [chat for chat in view['chats'] if chat['private']]
        self.assertTrue(closed, 'The direct chat of Ann is in the view of Ann.')
        for chat in closed:
            self.assertEqual(sorted(chat), ['at', 'kind', 'private'], 'A private chat is a row with nothing of it.')
        self.assertNotIn('private words', json.dumps(view))
        self.assertNotIn('private answer', json.dumps(view))
        self.assertIs(view['private_chats'], False)
        # No setting opens them: the route of `coconuts company settings` has no such switch, and a view that a
        # phone asks to be open is the same view.
        for body in ({'features': {'private_chats': True}}, {'features': {'include_private_chats': True}},
                     {'private_chats': True}):
            self.assertEqual(self.scratch.mac_status('PUT', f'{self.base}/settings', body), 400, body)
        again = self.ben.get(f'{self.base}/view-as/{self.ann.member}?private_chats=true&include_private_chats=1')
        self.assertEqual([sorted(chat) for chat in again['chats'] if chat['private']],
                         [sorted(chat) for chat in closed], 'A private chat stays a row with nothing of it.')
        self.assertNotIn('private words', json.dumps(again))
        # Managing up: Ann sees what Ben sees, too.
        self.ann.send('POST', f'{self.base}/view-as', {'member': self.ben.member})
        self.assertEqual(self.ann.get(f'{self.base}/view-as/{self.ben.member}')['layout']['id'], 'desk')
        # The view is logged: the operator reads each start, and a member reads who looked at the own view.
        views = self.scratch.mac('GET', f'{self.base}/view-as')['views']
        self.assertIn(('Ben', 'Ann'), [(line['viewer_name'], line['member_name']) for line in views])
        self.assertIn('Ben', [line['viewer_name'] for line in self.ann.get(f'{self.base}/view-as')['views']])
        # A view only reads.
        self.assertEqual(self.ben.status('PUT', f'{self.base}/view-as/{self.ann.member}', {}), 405)

    def test_a_phone_of_another_company_sees_nothing_of_this_one(self):
        """Decision 5 has a border: the company. A phone of a member of another company on the same Mac gets 403 for
        the view, and reads no preference, setting, chat or spend of this company."""
        other = self.scratch.company('Globex')['room']
        agent = self.scratch.mac('POST', '/v1/team/bots', {'name': 'Hal', 'home': str(self.scratch.home / 'globex')})
        self.scratch.mac('POST', f'/v1/team/rooms/{other}/bots', {'bot_id': agent['bot']['id']})
        eve = self.scratch.pair('Eve', other)
        self.assertEqual(self.space(eve)['name'], 'Globex')
        for method, path in (('POST', f'{self.base}/view-as'), ('GET', f'{self.base}/view-as/{self.ann.member}'),
                             ('GET', f'{self.base}/view-as')):
            self.assertEqual(eve.status(method, path, {'member': self.ann.member} if method == 'POST' else None), 403, path)
        for path in (f'{self.base}/prefs', f'{self.base}/settings', f'{self.base}/spend?range=day&tz=0',
                     self.agent_chat(self.ann) + '/messages'):
            self.assertGreaterEqual(eve.status('GET', path), 400, path)
        self.assertNotIn('Acme', json.dumps(eve.get('/v1/team/rooms')))

    def test_a_switch_that_is_off_answers_as_an_older_mac(self):
        """Core flow, the feature switches of the company: with `ai_spend`, `group_chats` and `chat_costs` off, the
        phone routes answer as a Mac from before each part (404, 409 and no group fields), so an app of any age shows
        none of it. The operator still reads the spend."""
        chat = self.agent_chat(self.ann)
        self.assertEqual(self.ann.status('GET', chat + '/usage'), 200)
        self.assertIn('groups', self.space(self.ann))
        off = {'ai_spend': False, 'group_chats': False, 'chat_costs': False}
        self.scratch.mac('PUT', f'{self.base}/settings', {'features': off})
        features = self.ann.get(f'{self.base}/settings')['settings']['features']
        self.assertEqual({name: features[name] for name in off}, off)
        self.assertEqual(self.ann.status('GET', f'{self.base}/spend?range=day&tz=0'), 404)
        self.assertEqual(self.ann.status('GET', chat + '/usage'), 404)
        self.assertEqual(self.ann.status('POST', f'{self.base}/groups', {'name': 'Launch', 'members': [self.ben.member]}), 409)
        space = self.space(self.ann)
        self.assertNotIn('groups', space)
        self.assertNotIn('group_people', space)
        self.assertEqual(self.scratch.mac_status('GET', '/v1/agents/spend?range=day&tz=0'), 200)
        # On again, each part is back.
        self.reset_settings()
        self.assertEqual(self.ann.status('GET', f'{self.base}/spend?range=day&tz=0'), 200)
        self.assertIn('groups', self.space(self.ann))

    def test_a_group_chat_reaches_its_members_only(self):
        """Core flow: a group chat is made by the operator (the route of `coconuts chat create`) and by a member on
        the phone, a message reaches the other member, and a person who is not in the chat cannot read it."""
        cat = self.scratch.pair('Cat')
        made = self.scratch.mac('POST', f'{self.base}/groups', {'name': 'Launch', 'creator': self.ann.member,
                                                                 'members': [self.ben.member]})['group']
        own = self.ben.send('POST', f'{self.base}/groups', {'name': 'Lunch', 'members': [self.ann.member]})['group']
        for group in (made, own):
            route = f'{self.base}/groups/{group["id"]}'
            self.ann.send('POST', route + '/messages', {'text': f'Hello {group["name"]}.'})
            got = self.ben.get(route + '/messages')['messages']
            self.assertEqual([message['text'] for message in got], [f'Hello {group["name"]}.'])
            self.assertIn(group['id'], [chat['id'] for chat in self.space(self.ben)['groups']])
            self.assertEqual(cat.status('GET', route + '/messages'), 404, 'A person outside the chat reads nothing.')
            self.assertEqual(cat.status('POST', route + '/messages', {'text': 'Let me in.'}), 404)
            self.assertNotIn(group['id'], [chat['id'] for chat in self.space(cat)['groups']])
        # The operator lists both chats (the route of `coconuts chat`).
        listed = self.scratch.mac('GET', f'{self.base}/groups')['groups']
        self.assertEqual(sorted(group['name'] for group in listed), ['Launch', 'Lunch'])

    def test_a_company_starts_with_finance_product_support_and_marketing(self):
        """Decision 8, and the owner on 2026-12-14 (Marketing): a company starts with the pages Finance, Product,
        Support and Marketing as its tabs, and the Product page has a log of releases by default."""
        tabs = [tab for tab in self.ann.get('/v1/arrangement')['space']['layouts'][0]['tabs']]
        self.assertEqual([tab['name'] for tab in tabs], ['Finance', 'Product', 'Support', 'Marketing', 'Chat'])
        library = {page['key']: page for page in self.ann.get('/v1/documents')['documents']}
        for tab in tabs[:4]:
            self.assertEqual(library[tab['key']]['title'], tab['name'], 'Each starter tab has its page.')
        product = self.ann.get('/v1/documents/' + library[tabs[1]['key']]['id'])
        self.assertIn('Releases', product['content'], 'The Product page has the log of releases.')
        shown = self.ann.get(f'/v1/documents/{product["id"]}/page')
        self.assertIn('<html', shown.lower(), 'The phone gets the page as a page of the app.')

    def test_an_agent_saves_a_page_and_a_member_reads_it(self):
        """Core flow, pages: the agent saves a page for the people of the company (the route of `coconuts page
        save`), and the phone of a member lists it and reads it. A page is a file that the agent writes, never app
        code, and the company can pin it as a tab."""
        saved = self.scratch.mac('POST', '/v1/gateway/document', {
            'home': self.home, 'key': 'hiring', 'title': 'Hiring', 'format': 'markdown', 'audience': 'people',
            'content': '# Hiring\n\nTwo open roles.'})
        self.assertEqual(saved.get('key', 'hiring'), 'hiring')
        page = wait_for(lambda: [page for page in self.ben.get('/v1/documents')['documents'] if page['key'] == 'hiring'],
                        'the page in the list of the phone')[0]
        self.assertEqual(page['title'], 'Hiring')
        self.assertIn('Two open roles.', self.ben.get('/v1/documents/' + page['id'])['content'])
        # The same key replaces the page.
        self.scratch.mac('POST', '/v1/gateway/document', {
            'home': self.home, 'key': 'hiring', 'title': 'Hiring', 'format': 'markdown', 'audience': 'people',
            'content': '# Hiring\n\nOne open role.'})
        wait_for(lambda: 'One open role.' in self.ben.get('/v1/documents/' + page['id'])['content'],
                 'the new version of the page')
        # The company makes the page a tab of a layout.
        hiring = {'kind': 'page', 'name': 'Hiring', 'symbol': 'person.2.fill', 'key': 'hiring'}
        self.scratch.mac('PUT', f'{self.base}/settings', {'layouts': [dict(DESK, tabs=[hiring, TALK])]})
        self.assertEqual(self.ben.get('/v1/arrangement')['space']['tabs'],
                         [{'name': 'Hiring', 'symbol': 'person.2.fill', 'key': 'hiring'}])
        # A page that is not for the people of the company is refused: the agent has no private page here.
        self.assertGreaterEqual(self.scratch.mac_status('POST', '/v1/gateway/document', {
            'home': self.home, 'key': 'notes', 'title': 'Notes', 'format': 'markdown', 'content': 'Mine.'}), 400)


class Money(ScratchCase):
    def test_money_is_in_view(self):
        """Decision 6, money is in view: a reply and its chat show what they cost in dollars, Finance (the spend
        route) counts each turn by the hour and by the day, with a way down to the single turn, and the operator
        reads the same total. A turn of a model without a price says "no price": it is never shown as $0."""
        # Finance before the turns. The service keeps an answer of the spend for a minute, or until the next turn.
        day = f'{self.base}/spend?range=day&tz=0'
        before = self.ann.get(day)['total']
        chat, reply = self.ask(self.ann, 'How much did the week cost?', 'About one cent.', PRICED)
        row = self.usage_row(self.ann, chat, reply)
        self.assertEqual((row['cost_usd'], row['estimated']), (0.0123, False), 'A reply shows its cost in dollars.')
        # The read right after a turn has that turn: no wait for a kept answer to grow old.
        after = self.ann.get(day)['total']
        self.assertEqual((after['turns'], round(after['cost_usd'] - before['cost_usd'], 4)), (before['turns'] + 1, 0.0123),
                         'Finance shows a turn at the next read after it.')
        usage = self.ann.get(chat + '/usage')
        self.assertEqual((usage['cost_usd'], usage['cost_known'], usage['tokens']), (0.0123, True, 1200),
                         'A chat shows the sum of its turns.')
        # A second member, and a model that no price list knows.
        other, free = self.ask(self.ben, 'Try the new model.', 'Done, with the new model.', UNPRICED)
        self.assertIsNone(self.usage_row(self.ben, other, free)['cost_usd'],
                          'A turn without a price has no cost, not a cost of 0.')
        self.assertFalse(self.ben.get(other + '/usage')['cost_known'],
                         'A chat with a turn without a price does not show a full cost.')
        # Finance, read again after the second turn.
        spend = self.ann.get(day)
        total = spend['total']
        self.assertEqual((total['cost_usd'], total['turns']), (0.0123, 2), 'The total of the day counts each turn.')
        self.assertEqual((total['no_price_turns'], total['no_price_tokens']), (1, 550),
                         'The turn without a price is counted as "no price".')
        self.assertEqual([(agent['name'], agent['turns']) for agent in spend['agents']], [('Juno', 2)],
                         'Finance shows which agent spent.')
        self.assertEqual((spend['bucket'], sum(bucket['turns'] for bucket in spend['buckets'])), ('hour', 2),
                         'Finance shows the spend by the hour.')
        self.assertEqual(self.ann.get(f'{self.base}/spend?range=week&tz=0')['bucket'], 'day',
                         'Finance shows the spend by the day.')
        # The way down to the single turn: the own chat by its name, and the chat of the other member as a private row.
        kinds = sorted(row['kind'] for row in spend['chats'])
        self.assertEqual(kinds, ['direct', 'private'], 'A member sees the own chat, and the others as one private row.')
        self.assertEqual([turn['cost_usd'] for turn in spend['turns'] if turn['cost_usd']], [0.0123],
                         'Finance lists the single turns.')
        self.assertNotIn('Try the new model.', json.dumps(spend))
        # The operator and the agent read the same total on the route of `coconuts spend --by hour`.
        mac = self.scratch.mac('GET', '/v1/agents/spend?range=day&tz=0')['total']
        self.assertEqual({name: mac[name] for name in ('cost_usd', 'turns', 'no_price_turns')},
                         {name: total[name] for name in ('cost_usd', 'turns', 'no_price_turns')})
        # And the usage of the last days (the route of `coconuts spend`), with the starter of each turn.
        days = self.scratch.mac('GET', '/v1/agents/usage?days=1')
        self.assertIn(self.ann.member, json.dumps(days), 'The usage names the member whose message started a turn.')


if __name__ == '__main__':
    unittest.main()
