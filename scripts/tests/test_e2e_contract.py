"""End to end: what holds the three parts of Coconuts together, checked against the running service.

- The service first, then the command, then the app (VISION.md, "What is decided", 7): each route that the app
  calls is a route of the service, and each has its `coconuts` command, or the decision in this file why only the
  phone of a member does it.
- An installed phone keeps working: the routes and the field names that an app of before reads are still there.
- Coconuts is for any company (decision 1): the checks that keep the name of one company out pass on this tree.

A change that adds a route to the app fails here until the route has a line in ROUTES or WORDS below, with its
command. That is the point: write the command first.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from e2e_support import ROOT, Refused, ScratchCase, tool_path  # noqa: E402

APP = ROOT / 'exact/app.ts'
TOOL_SOURCE = ROOT / 'mac/Sources/CoconutTool/main.swift'
# The answers of the service to a route that it does not have (Service.refuse, team_phones.NO_ROUTE).
NO_ROUTE = ('Coconuts on this Mac does not serve this request.', 'This route was not found.')
# A route of the app that has no command stays so by a decision, and says which one. Each reason names, in backticks,
# the command that reads the result. BY_DECISION below is the whole list: a new entry is a new decision.
WORDS_OF_A_PERSON = ('The words of a person are only theirs: no command writes a message, or sends a file for one, in '
                     'the name of a member. The agent writes as itself with `chat send`.')
PRIVATE = ('A chat of a member with the agent is private to that member (VISION.md, "What is decided", 5: a view of '
           'another member shows no word of it). The operator reads what it cost with `spend --by`.')
OWN_PHONE = ('The state of one phone, which nobody sets for a person: {}. The operator reads the result with `{}`.')
ASKED = ('A question that the app asks the service about the words that a person types. It changes nothing. Its cost '
         'is in `spend --by`.')
NO_SIGN_IN = 'A member has no sign-in to Google on the Mac, so the answer is always "not connected". See `status`.'

# Each route that exact/app.ts names from its start, with the request that proves it and its command. {room} is the
# company, {agent} the agent as the phone names it. A route of the relay is not a route of the Mac.
RELAY = {'/v1/rendezvous', '/v1/tunnels'}
ROUTES = {
    '/v1/pair': ('POST', '/v1/pair', 'member invite'),
    '/v1/state': ('GET', '/v1/state', 'status'),
    '/v1/updates': ('GET', '/v1/updates?after=0&wait=0', 'status'),
    '/v1/team/rooms': ('GET', '/v1/team/rooms', 'company'),
    '/v1/arrangement': ('GET', '/v1/arrangement', 'member layout'),
    '/v1/documents': ('GET', '/v1/documents', 'page read'),
    '/v1/state/settings': ('GET', '/v1/state/settings', OWN_PHONE.format(
        'the notification settings, which the app has no screen for since 2026-12-09 and which decide nothing',
        'member prefs')),
    '/v1/device/push': ('GET', '/v1/device/push', OWN_PHONE.format(
        'the registration of this phone for notifications, with its token', 'member')),
    '/v1/device/github': ('GET', '/v1/device/github', OWN_PHONE.format(
        'the GitHub token this phone handed the Mac for its notices', 'member')),
    '/v1/push/config': ('GET', '/v1/push/config', OWN_PHONE.format(
        'what this phone needs to register for notifications', 'member')),
    '/v1/settings/github': ('GET', '/v1/settings/github', 'github status'),
    '/v1/settings/google': ('GET', '/v1/settings/google', NO_SIGN_IN),
    '/v1/decide': ('POST', '/v1/decide', ASKED),
}
# Each word that exact/app.ts puts after a company (/v1/team/rooms/<company>/...) or after a chat of it.
WORDS = {
    'settings': ('GET', '{room}/settings', 'company settings'),
    'prefs': ('GET', '{room}/prefs', 'member prefs'),
    'view-as': ('GET', '{room}/view-as', 'member views'),
    'spend': ('GET', '{room}/spend?range=day&tz=0', 'spend --by'),
    'groups': ('GET', '{room}/groups', 'chat create'),
    'files': ('POST', '{room}/files', WORDS_OF_A_PERSON),
    'directs': ('GET', '{room}/directs/{agent}/messages', PRIVATE),
    'messages': ('GET', '{room}/directs/{agent}/messages', WORDS_OF_A_PERSON),
    'threads': ('GET', '{room}/directs/{agent}/threads', PRIVATE),
    'usage': ('GET', '{room}/directs/{agent}/usage', 'spend --by'),
    'read': ('POST', '{room}/directs/{agent}/read', OWN_PHONE.format(
        'how far this person read a chat', 'chat')),
    'reaction': ('PUT', '{room}/directs/{agent}/messages/' + '0' * 32 + '/reaction', OWN_PHONE.format(
        'the reaction of this person to a message', 'chat')),
    'leave': ('POST', '{room}/groups/' + '0' * 32 + '/leave', 'chat remove'),
}
# The routes of the app that stay without a command, by the decisions above. The list only shrinks.
BY_DECISION = {'/v1/state/settings', '/v1/device/push', '/v1/device/github', '/v1/push/config', '/v1/settings/google',
               '/v1/decide', 'files', 'directs', 'messages', 'threads', 'read', 'reaction'}
# What a person does in the app, and the form of the command that does it for an operator and an agent. A new
# capability of the app gets a line here, and its command first.
CAPABILITIES = (
    ('see the companies of this Mac, with their members and agents', 'company [--json]'),
    ('make a company', 'company create <name>'),
    ('join a company with an invite link', 'company join'),
    ('leave a company', 'company leave'),
    ('see the layouts and the switches of the company', 'company settings [--company'),
    ('set what the people of the company see', 'company settings set <setting> <value>'),
    ('see what each member chose', 'member prefs'),
    ('see the layout of a member, and place the member on a layout of the company', 'member layout <member>'),
    ('see who looked at the app as which member', 'member views'),
    ('pair the phone of a member', 'member invite <name>'),
    ('remove a phone or a member', 'member remove'),
    ('declare an agent and add it to the company', 'agent add <agent>'),
    ('let the agent answer in its chats', 'agent connect-chat <agent>'),
    ('see the group chats', 'chat [--company'),
    ('make a group chat', 'chat create <name> --creator'),
    ('add members to a group chat', 'chat add <chat>'),
    ('take a member out of a group chat', 'chat remove <chat>'),
    ('write in a chat as the agent, and never as a member', 'chat send <chat> --agent'),
    ('save a page for the people of the company', 'page save --home'),
    ('read a page', 'page read --home'),
    ('delete a page', 'page delete --home'),
    ('see what the agents spend, by hour, day, agent, chat, model and turn', 'spend --by hour|day|agent|chat|model|kind|turn'),
    ('set up a Mac for a company', 'setup company'),
)

# The field names that an installed phone reads in the answers that it needs to start, to show a chat and to show
# money. A new field is no change for it. A field that goes, or gets another name, breaks it.
FIELDS = {
    'company': ['bot_directs', 'bots', 'chats', 'directs', 'group_people', 'groups', 'member', 'member_name',
                'members', 'name', 'room', 'state'],
    'agent of a company': ['direct', 'id', 'name', 'this_mac'],
    'chat of a company': ['bot', 'bot_name', 'last_message', 'member', 'typing', 'unread'],
    'state': ['bots', 'cursor', 'decisions', 'has', 'messages', 'server_time', 'space_name', 'tasks'],
    'layout': ['by', 'default', 'layout', 'layouts', 'tabs'],
    'one layout': ['id', 'name', 'oneBar', 'tabs'],
    'tab of before the layouts': ['key', 'name', 'symbol'],
    'message': ['created_at', 'edited_at', 'files', 'first', 'id', 'reactions', 'reply', 'reply_to', 'text', 'this_mac'],
    'usage of a chat': ['cost_estimated', 'cost_known', 'cost_usd', 'tokens', 'turn_count', 'turns'],
    'usage of a turn': ['cache_read_tokens', 'cache_write_tokens', 'cost_usd', 'estimated', 'input_tokens', 'message',
                        'model', 'output_tokens', 'reasoning_tokens', 'seconds'],
    'spend': ['agents', 'bucket', 'buckets', 'chats', 'end', 'kinds', 'models', 'now', 'range', 'start', 'total',
              'turns', 'utc_offset_minutes', 'work'],
    'total of the spend': ['before_usd', 'change', 'cost_usd', 'estimated_usd', 'known_usd', 'no_price_tokens',
                           'no_price_turns', 'pace', 'tokens', 'turns'],
    'settings of a company': ['default', 'features', 'layouts'],
    'page': ['bot_id', 'format', 'id', 'key', 'pinned', 'title', 'updated_at', 'version'],
}


def app_routes() -> tuple[set[str], set[str]]:
    """The routes that exact/app.ts names: each start of a route (`/v1/...` up to the first value), and each word
    that it puts after a company or a chat of a company. A comment names no route."""
    lines = [line for line in APP.read_text().splitlines() if not line.lstrip().startswith(('//', '*', '/*'))]
    starts, words = set(), set()
    for line in lines:
        starts |= {start.rstrip('/') for start in re.findall(r"""['"`](?:\$\{RELAY\w*\})?(/v1/[a-z/_-]+)""", line)}
        for path in re.findall(r"""(?:/v1/team/rooms/\$\{|\$\{(?:base|spaceBase|path|chatBase\(\w+\))\})[^'"\s;]*""", line):
            words |= set(re.findall(r'[})]/([a-z][a-z-]*)', path)) | set(re.findall(r'`([a-z]+)/\$\{', path))
    return starts, words


def help_text() -> str:
    """What `coconuts help` prints: from the built command, or on a machine without it from the source of the
    command, which holds the same text."""
    path = tool_path()
    if path is None:
        return TOOL_SOURCE.read_text()
    return subprocess.run([str(path), 'help'], capture_output=True, text=True, timeout=60, check=True).stdout


class Contract(ScratchCase):
    def test_each_route_of_the_app_is_a_route_of_the_service(self):
        """Decision 7, the service first: each route that the app calls exists in the service. A route that only
        the app knows fails here, and so does a route that the service lost."""
        starts, words = app_routes()
        self.assertEqual(starts - RELAY, set(ROUTES), 'The routes that exact/app.ts names from their start changed. '
                         'Give each new one a line in ROUTES, with the command that does the same.')
        self.assertEqual(words, set(WORDS), 'The routes of a company that exact/app.ts names changed. Give each new '
                         'one a line in WORDS, with the command that does the same.')
        places = {'room': f'/v1/team/rooms/{self.room}', 'agent': self.space(self.ann)['bots'][0]['id']}
        for name, (method, path, _) in {**ROUTES, **WORDS}.items():
            path = path.format(**places)
            try:
                self.ann.send(method, path, {} if method != 'GET' else None)
            except Refused as refused:
                self.assertNotIn(refused.status, (405, 500, 503), f'{method} {path}: {refused.body}')
                self.assertNotIn(refused.body.get('error'), NO_ROUTE,
                                 f'The app calls {method} {path} ({name}), and the service has no such route.')
        # The check can tell a missing route: the service answers each of these as a route that it does not have.
        for path in ('/v1/no-such-route', f'{places["room"]}/no-such-part', f'{places["room"]}/directs/{places["agent"]}/no'):
            with self.assertRaises(Refused) as refused:
                self.ann.get(path)
            self.assertIn(refused.exception.body.get('error'), NO_ROUTE, path)

    def test_each_thing_of_the_app_has_a_command(self):
        """Decision 7, then the command: each thing that a person does in the app has a form of `coconuts` for an
        operator and an agent, and each route of the app names its command or says why only a member's own phone
        does it. No feature is in the app alone."""
        text = help_text()
        for what, form in CAPABILITIES:
            self.assertIn(form, text, f'No form of the command to {what}: coconuts help has no "{form}".')
        without = set()
        for name, (_, _, command) in {**ROUTES, **WORDS}.items():
            form = command
            if '`' in command:
                without.add(name)
                form = re.search(r'`([^`]+)`', command).group(1)
            self.assertTrue(re.search(rf'(?m)^\s+{re.escape(form)}\b', text),
                            f'The app route {name} names the command "coconuts {form}", and the help has no such form.')
        self.assertEqual(without, BY_DECISION, 'The routes of the app with no command changed. A route gets a command, '
                         'or a decision why only the phone of a member does it: write the decision as its reason.')
        # No form of the command writes in the name of a member.
        self.assertNotRegex(text, r'chat send[^\n]*--(as|member|from|writer)\b')
        # The nouns of the command are the words that the app shows, and the help lists no earlier name.
        usage = text if tool_path() else text[:text.index('// The earlier names.')]
        for noun in ('company', 'member', 'agent', 'chat', 'page', 'spend'):
            self.assertTrue(re.search(rf'(?m)^\s+{noun} ', usage), f'The help lists {noun}.')

    def test_an_installed_phone_reads_the_same_fields(self):
        """Compatibility: the routes and the field names that an installed phone reads are unchanged. An older app
        reads `rooms`, `bots`, `space_name`, `oneBar` and the other names of before the company was called a
        company, so they stay."""
        chat, reply = self.ask(self.ann, 'What changed?', 'Nothing that an older phone can see.',
                               {'harness': 'mote', 'model': 'claude-sonnet-4-5', 'input_tokens': 10,
                                'output_tokens': 5, 'cost_usd': 0.001})
        self.usage_row(self.ann, chat, reply)
        space = self.space(self.ann)
        layout = self.ann.get('/v1/arrangement')
        usage = self.ann.get(chat + '/usage')
        spend = self.ann.get(f'{self.base}/spend?range=day&tz=0')
        got = {
            'company': space, 'agent of a company': space['bots'][0], 'chat of a company': space['bot_directs'][0],
            'state': self.ann.get('/v1/state'), 'layout': layout['space'], 'one layout': layout['space']['layouts'][0],
            'tab of before the layouts': layout['space']['tabs'][0],
            'message': self.ann.get(chat + '/messages')['messages'][0],
            'usage of a chat': usage, 'usage of a turn': usage['turns'][0], 'spend': spend,
            'total of the spend': spend['total'], 'settings of a company': self.ann.get(f'{self.base}/settings')['settings'],
            'page': self.ann.get('/v1/documents')['documents'][0],
        }
        self.assertEqual(sorted(got), sorted(FIELDS))
        for name, fields in FIELDS.items():
            missing = sorted(set(fields) - set(got[name]))
            self.assertEqual(missing, [], f'An installed phone reads these fields of the {name}, and they are gone.')
        self.assertIn('arrangement', layout)
        # What an app of before 2026-12-10 merges with no check stays an empty list (AGENTS.md, Words).
        self.assertEqual(got['state']['decisions'], [])
        self.assertEqual(json.loads(json.dumps(space))['chats'], [])

    def test_coconuts_is_for_any_company(self):
        """Decision 1: the repository holds no name, host or key of one company, and a clone without a company file
        builds as the made-up company of company.example.json. (What a scratch service and the command print is
        read for such a name when the tests of each class end: e2e_support.ScratchCase.)"""
        for script in ('scripts/generic_check.py',), ('scripts/company.py', 'check'):
            result = subprocess.run([sys.executable, *script], cwd=ROOT, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, f'{" ".join(script)}:\n{result.stdout}{result.stderr}'[:2000])
        tracked = subprocess.run(['git', '-C', str(ROOT), 'ls-files', 'company.json'], capture_output=True, text=True)
        self.assertEqual(tracked.stdout.strip(), '', 'The company file of a deployment is not a file of this repository.')
        example = json.loads((ROOT / 'company.example.json').read_text())
        self.assertIn('Acme', json.dumps(example), 'The example company is the made-up company.')


if __name__ == '__main__':
    unittest.main()
