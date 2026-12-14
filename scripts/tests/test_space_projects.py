"""The projects of a space: a new chat of a phone starts in one or in none, and its agent works in the project's folder
(backend/coconut/space_settings.py, team_phones.py, team_turns.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402
from coconut.team_phones import NO_PROJECT  # noqa: E402

ROOM, MAC, SHARE = 'a' * 64, 'b' * 64, 'c' * 32
ANN = '1' * 64
AGENT = f't-{ROOM}-{SHARE}'
ROOMS = f'/v1/team/rooms/{ROOM}'
DIRECT = f'{ROOMS}/directs/{AGENT}'
STORE, APP = {'id': 'store', 'name': 'Store'}, {'id': 'app', 'name': 'App'}


class SpaceProjects(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        self.home = Path(self.root) / 'home'
        db = self.service.db
        with self.service.transaction():
            db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile, created_at)
                VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, 'Ann', '')", (ROOM, ANN))
            db.execute('INSERT INTO bots (id, data) VALUES (?, ?)',
                       ('agent1', json.dumps({'id': 'agent1', 'name': 'Juno', 'chat': True, 'home': str(self.home)})))
            db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)', (ROOM, 'agent1', SHARE))
            db.execute("INSERT INTO team_names (room, entry, member, kind, name) VALUES (?, ?, ?, 'bot', 'Juno')",
                       (ROOM, SHARE, MAC))
        self.service._push_later = lambda delay, *item: None
        self.service.team_request('PUT', f'{ROOMS}/settings', {'projects': [STORE, APP]})

    def send(self, data, repeat=''):
        return self.service.phone_request('POST', f'{DIRECT}/messages', data, (ROOM, ANN), repeat)

    def threads(self):
        return {t['id']: t for t in self.service.phone_request('GET', f'{DIRECT}/threads', {}, (ROOM, ANN))['threads']}

    def rules(self, thread):
        turn = self.service._team_take(ROOM, 'agent1', f'direct:{ANN}:{thread}')
        self.assertEqual(turn['thread'], thread)
        return turn['team']['rules']

    def test_a_new_chat_starts_in_a_project_and_its_agent_gets_the_folder(self):
        thread = self.send({'text': 'Plan the sale.', 'thread': 'new', 'project': 'store'})['thread']
        self.assertEqual(self.threads()[thread]['project'], STORE)
        rules = self.rules(thread)
        folder = self.home / 'projects' / 'store'
        self.assertIn(f'This chat is in the project Store of the company. Its folder is {folder}', rules)
        self.assertTrue(folder.is_dir())

    def test_a_new_chat_in_no_project_has_none(self):
        thread = self.send({'text': 'Hello.', 'thread': 'new'})['thread']
        self.assertNotIn('project', self.threads()[thread])
        self.assertNotIn('project', self.rules(thread))

    def test_a_project_that_the_space_does_not_have_or_an_old_chat_is_refused(self):
        main = self.send({'text': 'First.', 'thread': 'main'})
        for data in ({'text': 'A.', 'thread': 'new', 'project': 'gone'},
                     {'text': 'B.', 'thread': 'main', 'project': 'store'},
                     {'text': 'C.', 'project': 'store'},
                     {'text': 'D.', 'thread': 'new', 'project': ['store']}):
            with self.assertRaises(ServiceError) as refused:
                self.send(data)
            self.assertEqual((refused.exception.status, str(refused.exception)), (400, NO_PROJECT))
        self.assertEqual(list(self.threads()), [main['thread']])

    def test_a_repeat_of_the_send_starts_one_chat(self):
        first = self.send({'text': 'Ship it.', 'thread': 'new', 'project': 'app'}, repeat='5b1f3c9e-6a2d-4c1b-9e7a-0d2f1b3c4a5e')
        again = self.send({'text': 'Ship it.', 'thread': 'new', 'project': 'app'}, repeat='5b1f3c9e-6a2d-4c1b-9e7a-0d2f1b3c4a5e')
        self.assertEqual(first['thread'], again['thread'])
        self.assertEqual([t.get('project') for t in self.threads().values()], [APP])

    def test_a_chat_whose_project_the_space_removed_is_in_none(self):
        thread = self.send({'text': 'Plan the sale.', 'thread': 'new', 'project': 'store'})['thread']
        self.service.team_request('PUT', f'{ROOMS}/settings', {'projects': [APP]})
        self.assertNotIn('project', self.threads()[thread])
        self.assertNotIn('project', self.rules(thread))
        # The folder of the removed project stays.
        self.assertTrue((self.home / 'projects' / 'store').is_dir())


if __name__ == '__main__':
    unittest.main()
