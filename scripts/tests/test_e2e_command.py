"""End to end through the built `coconuts` command: the operator and the agent change the company with the command,
and the phone of a member reads the result (VISION.md, "What is decided", 7: the service first, then the command,
then the app).

These tests need the command of `cd mac && swift build --product CoconutTool`, so they run on a Mac. A machine
without it skips them, and test_e2e_core.py covers the same routes there. No test runs a form of the command that
starts Python from the install or talks to the relay of a deployment (member, member invite, member pair,
agent connect-chat, settings phones, status, update, setup).
"""
import json
from pathlib import Path
import re
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from e2e_support import ScratchCase, need_tool, wait_for  # noqa: E402

DESK = {'name': 'Support desk', 'tabs': [{'kind': 'page', 'name': 'Queue', 'symbol': 'tray.fill', 'key': 'support'},
                                         {'kind': 'chat', 'name': 'Talk', 'symbol': ''},
                                         {'kind': 'page', 'name': 'Money', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}]}
QUIET = {'name': 'No chat', 'tabs': [{'kind': 'page', 'name': 'Money', 'symbol': 'chart.xyaxis.line', 'key': 'grow'}]}
PRICED = {'harness': 'mote', 'model': 'claude-sonnet-4-5', 'provider': 'anthropic', 'input_tokens': 1000,
          'output_tokens': 200, 'cost_usd': 0.0123}


@need_tool
class Command(ScratchCase):
    @classmethod
    def make_company(cls):
        """The operator makes the company, declares its agent and adds it, each with the command."""
        tool = cls.scratch.tool_json
        cls.room = tool('company', 'create', cls.COMPANY, '--member-name', 'Operator', '--relay',
                        cls.scratch.relay.url)['room']['room']
        cls.home = str(cls.scratch.home / 'coconuts' / cls.COMPANY.lower())
        cls.agent = tool('agent', 'new', cls.AGENT, '--home', cls.home)['bot']['id']
        added = tool('agent', 'add', cls.AGENT)
        assert (added['in_space'], added['space']['name']) == (True, cls.COMPANY), added
        # `coconuts agent connect-chat --confirm` starts Python from the install and then sends this one route.
        cls.scratch.mac('PATCH', f'/v1/team/bots/{cls.agent}', {'chat': True})

    def setUp(self):
        self.addCleanup(self.scratch.tool, 'company', 'settings', 'reset')

    def set(self, *words: str) -> dict:
        return self.scratch.tool_json('company', 'settings', 'set', *words)

    def test_the_command_makes_a_company_that_a_phone_reads(self):
        """Core flow through the command: `coconuts company create`, `agent new` and `agent add` make a company
        with its agent, and the phone of a paired member reads the company, the agent and the layout."""
        space = self.space(self.ann)
        self.assertEqual((space['name'], [agent['name'] for agent in space['bots']]), ('Acme', ['Juno']))
        self.assertEqual(self.ann.get('/v1/arrangement')['space']['layout'], 'default')
        listed = self.scratch.tool_json('company')['rooms']
        self.assertEqual([(room['name'], room['is_admin']) for room in listed], [('Acme', True)])
        text = self.scratch.tool('company').stdout
        self.assertIn('Company: Acme', text)
        self.assertIn('Juno', text)

    def test_the_operator_sets_the_layouts_with_the_command(self):
        """Decisions 2 to 4 through the command: `coconuts company settings set` gives the company two layouts,
        one with Chat in the middle and one without Chat, the phone of a member reads the default and chooses the
        other, and `coconuts member prefs` shows the choice of each member and whether the member made it."""
        self.set('layout.desk', json.dumps(DESK), 'layout.quiet', json.dumps(QUIET))
        answer = self.set('layouts', 'desk,quiet,default,one-bar', 'default', 'desk')
        self.assertEqual(([layout['id'] for layout in answer['settings']['layouts']], answer['settings']['default']),
                         (['desk', 'quiet', 'default', 'one-bar'], 'desk'))
        seen = self.ann.get('/v1/arrangement')['space']
        self.assertEqual((seen['layout'], seen['by']), ('desk', 'default'))
        self.assertEqual([tab['kind'] for tab in seen['layouts'][0]['tabs']], ['page', 'chat', 'page'])
        self.assertEqual([tab['kind'] for tab in seen['layouts'][1]['tabs']], ['page'])
        self.ann.send('PUT', '/v1/arrangement', {'arrangement': {'layout': 'quiet'}})
        self.addCleanup(self.ann.send, 'PUT', '/v1/arrangement', {'arrangement': {}})
        prefs = self.scratch.tool_json('member', 'prefs')
        people = {person['name']: person['layout'] for person in prefs['members']}
        self.assertEqual((people['Ann']['id'], people['Ann']['by']), ('quiet', 'choice'))
        self.assertEqual((people['Ben']['id'], people['Ben']['by']), ('desk', 'default'))
        one = self.scratch.tool_json('member', 'prefs', 'Ann')
        self.assertEqual([person['name'] for person in one['members']], ['Ann'])
        self.assertIn('No chat', self.scratch.tool('member', 'prefs').stdout)
        # The command removes the chosen layout, and the member is on the default.
        self.set('layout.quiet', 'remove')
        self.assertEqual(self.ann.get('/v1/arrangement')['space']['layout'], 'desk')
        # A refusal of the service is a refusal of the command, and it changes nothing.
        refused = self.scratch.tool('company', 'settings', 'set', 'default', 'quiet', check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(self.scratch.tool_json('company', 'settings')['settings']['default'], 'desk')

    def test_the_operator_places_a_member_on_a_layout(self):
        """Decisions 2 and 4 through the command: `coconuts member layout` puts a member on a layout of the company,
        the phone of the member follows, the member can still choose another one, and what `member prefs` shows says
        each time who set it: the company, the member, or nobody."""
        self.set('layout.desk', json.dumps(DESK), 'layout.quiet', json.dumps(QUIET), 'default', 'desk')
        self.addCleanup(self.ann.send, 'PUT', '/v1/arrangement', {'arrangement': {}})

        def by() -> tuple:
            layout = self.scratch.tool_json('member', 'prefs', 'Ann')['members'][0]['layout']
            return layout['id'], layout['by']
        placed = self.scratch.tool_json('member', 'layout', 'Ann', 'quiet')['members']
        self.assertEqual([(row['name'], row['layout']['id'], row['layout']['by']) for row in placed],
                         [('Ann', 'quiet', 'company')])
        seen = self.ann.get('/v1/arrangement')
        self.assertEqual((seen['space']['layout'], seen['space']['by']), ('quiet', 'company'))
        self.assertEqual(self.ben.get('/v1/arrangement')['space']['layout'], 'desk', 'One member is placed, no other.')
        # The phone of another member reads who set it, in People of Settings: the company, not Ann.
        people = {person['name']: person['layout'] for person in self.ben.get(f'{self.base}/prefs')['members']}
        self.assertEqual((people['Ann']['id'], people['Ann']['by']), ('quiet', 'company'))
        self.assertIn('No chat', self.scratch.tool('member', 'layout', 'Ann').stdout)
        # The member chooses again on the phone, as the app does: the file as it is, with another layout.
        self.ann.send('PUT', '/v1/arrangement', {'arrangement': dict(seen['arrangement'], layout='desk')})
        self.assertEqual(by(), ('desk', 'choice'))
        self.assertIn('default', self.scratch.tool('member', 'layout', 'Ann', 'default').stdout)
        self.assertEqual(by(), ('desk', 'default'))
        # A layout that the company does not have is refused, and nothing changes.
        refused = self.scratch.tool('member', 'layout', 'Ann', 'mine', check=False)
        self.assertNotEqual(refused.returncode, 0)
        self.assertEqual(by(), ('desk', 'default'))

    def test_the_command_changes_who_is_in_a_group_chat_and_writes_as_the_agent(self):
        """Decision 7 through the command: `coconuts chat add` and `chat remove` change the members of a group chat,
        and `chat send` writes a message of the agent into it or into the direct chat with a member. No form writes
        in the name of a member."""
        cat = self.scratch.pair('Cat')
        made = self.scratch.tool_json('chat', 'create', 'Plan', '--creator', 'Ann', '--with', 'Ben', '--agent', 'Juno')['group']
        route = f'{self.base}/groups/{made["id"]}'
        self.ann.send('POST', route + '/messages', {'text': 'Who takes the launch?'})
        self.scratch.answer(self.home, 'I can draft the plan.')
        wait_for(lambda: len(self.ben.get(route + '/messages')['messages']) == 2, 'the reply of the agent in the chat')
        added = self.scratch.tool_json('chat', 'add', 'Plan', 'Cat')
        self.assertEqual(([member['name'] for member in added['group']['members']], added['added']),
                         (['Ann', 'Ben', 'Cat'], [cat.member]))
        self.assertEqual(len(cat.get(route + '/messages')['messages']), 2, 'A new member sees the older messages.')
        # The agent writes outside a turn, from standard input, and each member reads it under the name of the agent.
        self.scratch.tool('chat', 'send', 'Plan', '--agent', 'Juno', '--file', '-', stdin='The plan is on the page Launch.\n')
        newest = cat.get(route + '/messages')['messages'][0]
        self.assertEqual((newest['text'].strip(), newest['writer'], newest['writer_name']),
                         ('The plan is on the page Launch.', None, 'Juno'))
        # And to one member, in the direct chat of that member with the agent.
        self.scratch.tool('chat', 'send', '--to', 'Ben', '--agent', 'Juno', '--text', 'Ben, the numbers are ready.')
        direct = self.agent_chat(self.ben) + '/messages'
        found = wait_for(lambda: [message for message in self.ben.get(direct)['messages']
                                  if message['text'] == 'Ben, the numbers are ready.'], 'the message in the direct chat')
        self.assertFalse(found[0]['this_mac'], 'The message is of the agent, not of the member.')
        self.assertNotIn('Ben, the numbers are ready.', json.dumps(self.ann.get(self.agent_chat(self.ann) + '/messages')))
        # The member who made the chat goes. The others keep it, and the one who is in it the longest has that place.
        left = self.scratch.tool_json('chat', 'remove', made['id'], 'Ann')
        self.assertEqual(([member['name'] for member in left['group']['members']], left['removed']),
                         (['Ben', 'Cat'], [self.ann.member]))
        self.assertEqual(self.ann.status('GET', route + '/messages'), 404)
        self.assertTrue([group for group in self.ben.get(f'{self.base}/groups')['groups'] if group['mine']])
        # A refusal changes nothing: the last members, a member of no such name, and words in the name of a member.
        for words in (('chat', 'remove', 'Plan', 'Ben,Cat'), ('chat', 'add', 'Plan', 'Zed'),
                      ('chat', 'send', 'Plan', '--agent', 'Ben', '--text', 'As Ben.')):
            self.assertNotEqual(self.scratch.tool(*words, check=False).returncode, 0, words)
        self.assertEqual(self.scratch.tool('chat', 'send', 'Plan', '--as', 'Ben', '--text', 'As Ben.', check=False).returncode, 64)
        self.assertEqual(len(self.ben.get(route + '/messages')['messages']), 3)

    def test_the_operator_reads_who_looked_as_whom(self):
        """Decision 5 through the command: after a member looks at the app as another member, `coconuts member
        views` shows the line."""
        self.ben.send('POST', f'{self.base}/view-as', {'member': self.ann.member})
        self.assertEqual(self.ben.get(f'{self.base}/view-as/{self.ann.member}')['name'], 'Ann')
        views = self.scratch.tool_json('member', 'views')['views']
        self.assertIn(('Ben', 'Ann'), [(view['viewer_name'], view['member_name']) for view in views])
        self.assertIn('Ben', self.scratch.tool('member', 'views').stdout)
        # No word of the command opens the private chats of a member in a view: the company has no such switch.
        for word in ('private_chats', 'include_private_chats'):
            refused = self.scratch.tool('company', 'settings', 'set', word, 'on', check=False)
            self.assertNotEqual(refused.returncode, 0, word)
        self.assertIs(self.ben.get(f'{self.base}/view-as/{self.ann.member}')['private_chats'], False)

    def test_the_switches_of_the_command_reach_the_phone(self):
        """Core flow, the feature switches through the command: `coconuts company settings set feature.<name> off`
        makes the phone routes answer as an older Mac, and `on` brings each part back."""
        chat = self.agent_chat(self.ann)
        self.set('feature.ai_spend', 'off', 'feature.group_chats', 'off', 'feature.chat_costs', 'off')
        self.assertEqual(self.ann.status('GET', f'{self.base}/spend?range=week&tz=0'), 404)
        self.assertEqual(self.ann.status('GET', chat + '/usage'), 404)
        self.assertEqual(self.ann.status('POST', f'{self.base}/groups', {'name': 'Plan', 'members': [self.ben.member]}), 409)
        self.assertNotIn('groups', self.space(self.ann))
        self.set('feature.ai_spend', 'on', 'feature.group_chats', 'on', 'feature.chat_costs', 'on')
        self.assertEqual(self.ann.status('GET', f'{self.base}/spend?range=week&tz=0'), 200)
        self.assertEqual(self.ann.status('GET', chat + '/usage'), 200)
        self.assertIn('groups', self.space(self.ann))

    def test_the_command_makes_a_group_chat(self):
        """Core flow through the command: `coconuts chat create` makes a group chat for phone members by their
        names, a message reaches the other member, and `coconuts chat` lists it."""
        made = self.scratch.tool_json('chat', 'create', 'Launch', '--creator', 'Ann', '--with', 'Ben')['group']
        route = f'{self.base}/groups/{made["id"]}'
        self.ann.send('POST', route + '/messages', {'text': 'The launch is on Friday.'})
        self.assertEqual([message['text'] for message in self.ben.get(route + '/messages')['messages']],
                         ['The launch is on Friday.'])
        self.assertIn('Launch', [group['name'] for group in self.scratch.tool_json('chat')['groups']])
        self.assertIn('Launch', self.scratch.tool('chat').stdout)

    def test_the_agent_saves_a_page_with_the_command(self):
        """Core flow, pages through the command: an agent saves a page with `coconuts page save`, the phone of a
        member lists and reads it, and `coconuts page delete` takes it away."""
        save = ('page', 'save', '--home', self.home, '--key', 'hiring', '--title', 'Hiring', '--audience', 'people',
                '--file', '-')
        self.scratch.tool(*save, stdin='# Hiring\n\nTwo open roles.\n')
        page = wait_for(lambda: [page for page in self.ben.get('/v1/documents')['documents'] if page['key'] == 'hiring'],
                        'the page in the list of the phone')[0]
        self.assertEqual(page['title'], 'Hiring')
        self.assertIn('Two open roles.', self.ben.get('/v1/documents/' + page['id'])['content'])
        self.scratch.tool('page', 'delete', '--home', self.home, '--key', 'hiring')
        wait_for(lambda: 'hiring' not in [page['key'] for page in self.ben.get('/v1/documents')['documents']],
                 'the page to leave the list of the phone')

    def test_the_spend_of_the_command_agrees_with_the_phone(self):
        """Decision 6 through the command: after a turn, `coconuts spend --by turn --json` gives the same total of
        the day as the spend route of the phone, and `coconuts spend --json` counts the turn under its agent."""
        chat, reply = self.ask(self.ann, 'What did the day cost?', 'One cent.', PRICED)
        self.assertEqual(self.usage_row(self.ann, chat, reply)['cost_usd'], 0.0123)
        phone = self.ann.get(f'{self.base}/spend?range=day&tz=0')['total']
        command = self.scratch.tool_json('spend', '--by', 'turn', '--range', 'day', '--tz', '0')['total']
        self.assertEqual((command['cost_usd'], command['turns']), (phone['cost_usd'], phone['turns']))
        self.assertEqual((command['cost_usd'], command['turns']), (0.0123, 1))
        self.assertIn('$0.01', self.scratch.tool('spend', '--by', 'day', '--tz', '0').stdout,
                      'The table of the command shows dollars.')
        days = self.scratch.tool_json('spend', '--days', '1')
        self.assertIn('Juno', json.dumps(days))

    def test_the_earlier_names_still_work(self):
        """Compatibility: `coconuts space`, `coconuts team`, `--space`, `--team` and `--audience team` do what the
        names of today do, so a script and an agent of before the rename still work."""
        new = self.scratch.tool_json('company')
        for earlier in ('space', 'team'):
            self.assertEqual(self.scratch.tool_json(earlier)['rooms'][0]['room'], new['rooms'][0]['room'], earlier)
        settings = self.scratch.tool_json('company', 'settings', '--company', 'Acme')
        self.assertEqual(self.scratch.tool_json('space', 'settings', '--space', 'Acme'), settings)
        self.assertEqual(self.scratch.tool_json('company', 'settings', '--space', self.room), settings)
        self.assertEqual(self.scratch.tool_json('member', 'prefs', '--space', 'Acme'),
                         self.scratch.tool_json('member', 'prefs', '--company', 'Acme'))
        self.assertEqual(self.scratch.tool_json('chat', '--space', 'Acme'), self.scratch.tool_json('chat', '--company', 'Acme'))
        # `--team`, the earliest name, in each command that takes `--company`.
        for words in (('company', 'settings'), ('member', 'prefs'), ('member', 'views'), ('member', 'layout', 'Ann'),
                      ('chat',)):
            self.assertEqual(self.scratch.tool_json(*words, '--team', 'Acme'),
                             self.scratch.tool_json(*words, '--company', self.room), words)
        # `team add-agent` is `agent add`: a second add changes nothing, under each name.
        for words in (('team', 'add-agent', 'Juno'), ('agent', 'add', 'Juno', '--team', 'Acme'),
                      ('agent', 'add', 'Juno', '--space', 'Acme')):
            again = self.scratch.tool_json(*words)
            self.assertEqual((again['in_space'], again['changed']), (True, False), words)
        # The audience of a page: `team` is the earlier form of `people`.
        self.scratch.tool('page', 'save', '--home', self.home, '--key', 'old-name', '--title', 'Old name',
                          '--audience', 'team', '--file', '-', stdin='Saved with the earlier word.\n')
        self.addCleanup(self.scratch.tool, 'page', 'delete', '--home', self.home, '--key', 'old-name')
        wait_for(lambda: 'old-name' in [page['key'] for page in self.ann.get('/v1/documents')['documents']],
                 'the page of the earlier audience on the phone')
        # The help names the words of today, and says for an earlier name which command it is now.
        self.assertIn('The earlier name of company', self.scratch.tool('help', 'space').stdout)

    def test_a_wrong_word_changes_nothing(self):
        """Core flow, the forms of the command: a word that is no command, an unknown flag and a missing argument
        each print one line and exit with 64, and `coconuts help` lists the nouns that the app shows."""
        for words in (('compnay',), ('company', '--no-such-flag'), ('chat', 'create'), ('member', 'prefs', 'a', 'b')):
            result = self.scratch.tool(*words, check=False)
            self.assertEqual(result.returncode, 64, words)
            self.assertEqual(result.stdout, '', words)
        text = self.scratch.tool('help').stdout
        for noun in ('company', 'member', 'agent', 'chat', 'page', 'spend'):
            self.assertTrue(re.search(rf'(?m)^  {noun}\b', text), f'The help lists {noun}.')
        self.assertFalse(re.search(r'(?m)^  (space|team|phones|pair|pair-link)\b', text),
                         'The help lists no earlier name.')


if __name__ == '__main__':
    unittest.main()
