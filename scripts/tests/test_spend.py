"""The AI spend of a space over time (backend/coconut/spend.py)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.service import Service  # noqa: E402
from coconut.service_base import ServiceError  # noqa: E402
from coconut.spend import checked, spend, window  # noqa: E402
from coconut.team_turns import chat_id  # noqa: E402
from coconut.usage import TOKEN_FIELDS  # noqa: E402

# 2026-12-10 12:00:00 UTC.
NOON = 1796904000.0
DAY = 86400
PRICES = ('{"models": [{"model": "m", "provider": "*", "input": 2, "output": 10, "cache_read": 1, "cache_write": 4}]}')


def run(turn, at, cost=None, model='m', chat='a:work:helper-1', bot='a', seconds=30, starter='system', **tokens):
    return dict({field: 0 for field in TOKEN_FIELDS}, turn_id=turn, bot_id=bot, chat_id=chat, harness='mote',
                model=model, provider='', cost_usd=cost, started_at=at, ended_at=at + seconds, starter=starter, **tokens)


def one(row):
    return dict(key='work:a', kind='work', agent=row['bot_id'], agent_name='Juno')


class Window(unittest.TestCase):
    def test_a_day_starts_at_the_midnight_of_the_reader(self):
        start, end, step, count = window('day', NOON, 0)
        self.assertEqual((start, end, step, count), (NOON - 12 * 3600, NOON + 12 * 3600, 3600, 24))
        # Eight hours west of UTC it is four in the morning: the day started four hours ago.
        self.assertEqual(window('day', NOON, -480)[0], NOON - 4 * 3600)
        # Thirteen hours east it is one in the morning of the next day.
        self.assertEqual(window('day', NOON, 780)[0], NOON - 3600)

    def test_a_week_and_a_month_end_with_today(self):
        self.assertEqual(window('week', NOON, 0), (NOON + DAY / 2 - 7 * DAY, NOON + DAY / 2, DAY, 7))
        self.assertEqual(window('month', NOON, 0)[3], 30)

    def test_a_bad_range_or_offset_is_refused(self):
        self.assertEqual(checked(None, None), ('day', None))
        self.assertEqual(checked('week', '-480'), ('week', -480))
        for bad in (('year', None), ('day', 'x'), ('day', '900')):
            with self.assertRaises(ServiceError):
                checked(*bad)


class SpendSums(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        Path(self.root, 'prices.json').write_text(PRICES)

    def test_a_turn_counts_in_the_hour_of_its_start_and_the_edges_are_half_open(self):
        midnight = NOON - 12 * 3600
        report = spend([run('first', midnight, 1.0), run('last', midnight + 3600 - 0.001, 2.0),
                        run('next', midnight + 3600, 4.0), run('yesterday', midnight - 0.001, 8.0),
                        run('tomorrow', midnight + DAY, 16.0), run('too-old', midnight - DAY - 1, 32.0)],
                       self.root, 'day', NOON, 0, one)
        self.assertEqual([bucket['cost_usd'] for bucket in report['buckets'][:3]], [3.0, 4.0, 0.0])
        self.assertEqual(report['buckets'][0]['start'], midnight)
        self.assertEqual(report['buckets'][23]['before_usd'], 8.0)
        self.assertEqual((report['total']['cost_usd'], report['total']['turns']), (7.0, 3))
        self.assertEqual(report['total']['before_usd'], 8.0)
        self.assertEqual((report['bucket'], len(report['buckets'])), ('hour', 24))

    def test_the_offset_moves_a_turn_to_the_day_of_the_reader(self):
        # 01:00 UTC of 2026-12-10 is the evening of 2026-12-09 eight hours west of UTC.
        rows = [run('early', NOON - 11 * 3600, 1.0)]
        self.assertEqual(spend([dict(row) for row in rows], self.root, 'day', NOON, 0, one)['total']['cost_usd'], 1.0)
        west = spend([dict(row) for row in rows], self.root, 'day', NOON, -480, one)
        self.assertEqual((west['total']['cost_usd'], west['total']['before_usd']), (0.0, 1.0))
        self.assertEqual(west['utc_offset_minutes'], -480)
        week = spend([dict(row) for row in rows], self.root, 'week', NOON, -480, one)
        self.assertEqual([bucket['cost_usd'] for bucket in week['buckets']][-2:], [1.0, 0.0])

    def test_the_change_compares_with_the_period_before_up_to_the_same_point(self):
        report = spend([run('now', NOON - 3600, 3.0), run('morning', NOON - DAY - 3600, 2.0),
                        run('evening', NOON - DAY + 3600, 5.0)], self.root, 'day', NOON, 0, one)
        total = report['total']
        self.assertEqual((total['before_usd'], total['before_to_now_usd'], total['change']), (7.0, 2.0, 50))
        # The pace of a day is a projection: half of the day made 3.00, so the day makes 6.00.
        self.assertEqual(total['pace'], dict(usd=6.0, days=1))

    def test_no_pace_in_the_first_hours_and_no_change_without_a_period_before(self):
        early = NOON - 10 * 3600
        total = spend([run('a', early - 600, 1.0)], self.root, 'day', early, 0, one)['total']
        self.assertEqual((total['pace'], total['change']), (None, None))

    def test_the_pace_of_a_week_counts_from_the_first_recorded_turn(self):
        # The record starts two days before now: 4.00 in two days is 60.00 in thirty.
        total = spend([run('a', NOON - 2 * DAY, 3.0), run('b', NOON - 3600, 1.0)], self.root, 'week', NOON, 0,
                      one)['total']
        self.assertEqual(total['pace'], dict(usd=60.0, days=30))

    def test_an_estimate_a_given_cost_and_a_turn_without_a_price_stay_apart(self):
        report = spend([run('given', NOON - 60, 0.5, input_tokens=10),
                        run('priced', NOON - 120, None, input_tokens=1_000_000, output_tokens=100_000),
                        run('unpriced', NOON - 180, None, model='no-such-model', input_tokens=7)],
                       self.root, 'day', NOON, 0, one)
        total = report['total']
        self.assertEqual((total['cost_usd'], total['known_usd'], total['estimated_usd']), (3.5, 0.5, 3.0))
        self.assertEqual((total['turns'], total['no_price_turns'], total['no_price_tokens']), (3, 1, 7))
        models = {model['model']: model for model in report['models']}
        self.assertEqual((models['no-such-model']['cost_usd'], models['no-such-model']['no_price_turns']), (0.0, 1))
        self.assertTrue(models['m']['estimated'])
        self.assertEqual([turn['estimated'] for turn in report['turns']], [True, False])
        self.assertEqual(report['buckets'][11]['no_price_turns'], 1)

    def test_the_kinds_of_token_add_up_to_the_priced_spend(self):
        report = spend([run('a', NOON - 60, None, input_tokens=1_000_000, cache_write_tokens=500_000),
                        run('b', NOON - 90, 1.0, cache_read_tokens=1_000_000, output_tokens=100_000)],
                       self.root, 'day', NOON, 0, one)
        kinds = {kind['kind']: kind for kind in report['kinds']}
        self.assertEqual([kinds[name]['cost_usd'] for name in ('input', 'output', 'cache_read', 'cache_write')],
                         [2.0, 0.5, 0.5, 2.0])
        self.assertEqual(sum(kind['share'] for kind in report['kinds']), 100)
        self.assertEqual(report['chats'][0]['split']['cache_write_tokens'], 2.0)
        self.assertEqual(report['turns'][0]['split']['input_tokens'], 2.0)

    def test_an_empty_space_has_zero_and_every_bucket(self):
        report = spend([], self.root, 'month', NOON, 0, one)
        self.assertEqual((report['total']['cost_usd'], report['total']['turns'], report['total']['pace']), (0.0, 0, None))
        self.assertEqual((len(report['buckets']), report['agents'], report['chats'], report['turns']), (30, [], [], []))
        self.assertEqual([kind['share'] for kind in report['kinds']], [None] * 4)

    def test_the_dearest_turns_come_first_and_a_row_that_does_not_count_is_left_out(self):
        rows = [run(f't{index}', NOON - 60 - index, float(index)) for index in range(20)]
        rows.append(run('other', NOON - 5, 99.0, bot='elsewhere'))
        report = spend(rows, self.root, 'day', NOON, 0, lambda row: one(row) if row['bot_id'] == 'a' else None)
        self.assertEqual([turn['cost_usd'] for turn in report['turns']][:3], [19.0, 18.0, 17.0])
        self.assertEqual(len(report['turns']), 12)
        self.assertEqual(report['total']['cost_usd'], float(sum(range(20))))
        self.assertEqual(report['agents'][0]['share'], 100)


ROOM, MAC, SHARE = 'a' * 64, 'b' * 64, 'c' * 32
ANN, BEN = '1' * 64, '2' * 64
AGENT = f't-{ROOM}-{SHARE}'


class MemberView(unittest.TestCase):
    def setUp(self):
        self.root = os.path.realpath(tempfile.mkdtemp())
        (Path(self.root) / 'team-phones').write_text('')
        Path(self.root, 'prices.json').write_text(PRICES)
        self.service = Service(self.root, phones=True)
        self.addCleanup(self.service.close)
        db = self.service.db
        self.group, self.hidden, self.thread = 'd' * 32, 'e' * 32, 'f' * 32
        with self.service.transaction():
            db.execute('''INSERT INTO team_rooms (room, relay, name, member, admin, state, epoch, profile, created_at)
                VALUES (?, '', 'Acme', ?, ?, 'active', 0, '{}', '2026-12-10T00:00:00Z')''', (ROOM, MAC, MAC))
            for member, name in ((ANN, 'Ann'), (BEN, 'Ben')):
                db.execute("INSERT INTO team_phones (room, member, name, created_at) VALUES (?, ?, ?, '')",
                           (ROOM, member, name))
            db.execute('INSERT INTO bots (id, data) VALUES (?, ?)',
                       ('agent1', json.dumps({'id': 'agent1', 'name': 'Juno', 'chat': True, 'home': self.root + '/home'})))
            db.execute('INSERT INTO bots (id, data) VALUES (?, ?)',
                       ('agent2', json.dumps({'id': 'agent2', 'name': 'Not shared', 'home': self.root + '/other'})))
            db.execute('INSERT INTO team_shares (room, bot, entry) VALUES (?, ?, ?)', (ROOM, 'agent1', SHARE))
            db.execute("INSERT INTO team_names (room, entry, member, kind, name) VALUES (?, ?, ?, 'bot', 'Juno')",
                       (ROOM, SHARE, MAC))
            db.execute('''INSERT INTO team_direct_threads (room, member, bot, thread, title) VALUES (?, ?, ?, ?, ?)''',
                       (ROOM, ANN, SHARE, self.thread, 'Refund policy'))
            db.execute('''INSERT INTO team_direct_threads (room, member, bot, thread, title) VALUES (?, ?, ?, ?, ?)''',
                       (ROOM, BEN, SHARE, 'f' * 31 + '0', 'A secret of Ben'))
            for group, name, members in ((self.group, 'Launch', (ANN, BEN)), (self.hidden, 'Only Ben', (BEN,))):
                db.execute("INSERT INTO team_groups (room, id, name, creator, bot, created_at) VALUES (?, ?, ?, ?, ?, '')",
                           (ROOM, group, name, BEN, SHARE))
                for member in members:
                    db.execute('INSERT INTO team_group_members (room, grp, member) VALUES (?, ?, ?)', (ROOM, group, member))
            rows = [
                ('own', chat_id(ROOM, 'agent1', ANN, self.thread), 'agent1', ANN, 1.0),
                ('own-main', chat_id(ROOM, 'agent1', ANN), 'agent1', ANN, 0.5),
                ('bens', chat_id(ROOM, 'agent1', BEN, 'f' * 31 + '0'), 'agent1', BEN, 4.0),
                ('group', chat_id(ROOM, 'agent1', self.group, group=self.group), 'agent1', BEN, 2.0),
                ('hidden-group', chat_id(ROOM, 'agent1', self.hidden, group=self.hidden), 'agent1', BEN, 8.0),
                ('helper', 'agent1:work:helper-9', 'agent1', 'system', 16.0),
                ('other-space', chat_id('9' * 64, 'agent1', ANN), 'agent1', ANN, 32.0),
                ('not-shared', 'agent2:work:helper-1', 'agent2', 'system', 64.0),
                ('title-ann', 'title', 'title', ANN, 0.25),
                ('title-stranger', 'title', 'title', '7' * 64, 128.0)]
            for turn, chat, bot, starter, cost in rows:
                db.execute('INSERT INTO turn_usage (turn_id, bot_id, chat_id, harness, model, provider, input_tokens, '
                           'output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, cost_usd, started_at, '
                           "ended_at, starter) VALUES (?, ?, ?, 'mote', 'm', '', 10, 5, 0, 0, 0, ?, ?, ?, ?)",
                           (turn, bot, chat, cost, NOON - 600, NOON - 590, starter))

    def ask(self, member, **query):
        return self.service._phone_spend(ROOM, member, query, now=NOON)

    def test_a_member_sees_the_sums_of_the_space_and_only_the_names_of_its_own_chats(self):
        report = self.ask(ANN, range='day', tz='0')
        self.assertEqual(report['room'], ROOM)
        self.assertEqual(report['total']['cost_usd'], 1.0 + 0.5 + 4.0 + 2.0 + 8.0 + 16.0 + 0.25)
        chats = {chat['key']: chat for chat in report['chats']}
        self.assertEqual(set(chats), {f'direct:{AGENT}:{self.thread}', f'direct:{AGENT}:main', f'group:{self.group}',
                                      'private', f'work:{AGENT}', 'coconuts:title'})
        own = chats[f'direct:{AGENT}:{self.thread}']
        self.assertEqual((own['title'], own['bot'], own['thread'], own['cost_usd']), ('Refund policy', AGENT, self.thread, 1.0))
        self.assertEqual(chats[f'group:{self.group}']['title'], 'Launch')
        # Every chat of another member is one row: no title, no ID, no member and no number of chats.
        private = chats['private']
        self.assertEqual((private['cost_usd'], private['turns'], private['agent']), (12.0, 2, ''))
        self.assertFalse({'title', 'bot', 'thread', 'group', 'member_name', 'chats'} & set(private))
        text = json.dumps(report)
        for secret in ('A secret of Ben', 'Only Ben', self.hidden, BEN, 'f' * 31 + '0', 'Not shared'):
            self.assertNotIn(secret, text)
        hidden = [turn for turn in report['turns'] if turn['kind'] == 'private']
        self.assertEqual([turn['cost_usd'] for turn in hidden], [8.0, 4.0])
        self.assertFalse({'title', 'bot', 'thread', 'group'} & set(hidden[0]))
        self.assertEqual([(agent['name'], agent['cost_usd']) for agent in report['agents']],
                         [('Juno', 31.5), ('Coconuts', 0.25)])

    def test_the_other_member_sees_the_same_total_and_its_own_names(self):
        report = self.ask(BEN, range='day', tz='0')
        self.assertEqual(report['total']['cost_usd'], self.ask(ANN, range='day', tz='0')['total']['cost_usd'])
        titles = {chat.get('title') for chat in report['chats']}
        self.assertTrue({'A secret of Ben', 'Only Ben', 'Launch'} <= titles)
        self.assertNotIn('Refund policy', titles)

    def test_the_route_of_the_phone_answers_only_for_its_space(self):
        path = f'/v1/team/rooms/{ROOM}/spend'
        answer = self.service.phone_request('GET', path, {'range': 'week'}, (ROOM, ANN))
        self.assertEqual((answer['range'], answer['bucket'], len(answer['buckets'])), ('week', 'day', 7))
        with self.assertRaises(ServiceError) as refused:
            self.service.phone_request('GET', f'/v1/team/rooms/{"9" * 64}/spend', {}, (ROOM, ANN))
        self.assertEqual(refused.exception.status, 404)
        with self.assertRaises(ServiceError) as refused:
            self.service.phone_request('GET', path, {'range': 'year'}, (ROOM, ANN))
        self.assertEqual(refused.exception.status, 400)

    def test_an_answer_is_kept_until_the_next_turn_is_recorded(self):
        """Finance shows a turn at the next read after it: the kept answer goes when a usage row is written."""
        def add(turn, cost):
            with self.service.transaction():
                self.service.db.execute(
                    'INSERT INTO turn_usage (turn_id, bot_id, chat_id, harness, model, provider, input_tokens, '
                    'output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, cost_usd, started_at, '
                    "ended_at, starter) VALUES (?, 'agent1', ?, 'mote', 'm', '', 10, 5, 0, 0, 0, ?, ?, ?, ?)",
                    (turn, chat_id(ROOM, 'agent1', ANN), cost, time.time() - 2, time.time() - 1, ANN))

        def total(member=ANN):
            return self.service._phone_spend(ROOM, member, {'range': 'month', 'tz': '0'})['total']['cost_usd']
        add('now-1', 3.0)
        first = total()
        # A row that the service did not record (a write past it) shows only when the kept answer is old.
        add('now-2', 5.0)
        self.assertEqual(total(), first, 'A second read in the same minute is the kept answer.')
        # The service records a turn (Usage.usage_wrote): the next read of each member has it.
        self.service.usage_wrote()
        self.assertEqual(total(), first + 5.0)
        self.assertEqual(total(BEN), first + 5.0)
        self.assertEqual(self.service.spend_report('month', '0')['total']['cost_usd'],
                         self.service.spend_report('month', '0')['total']['cost_usd'])

    def test_the_tool_of_the_mac_sees_every_agent_with_the_member_and_no_title(self):
        report = self.service.spend_report('day', '0', now=NOON)
        self.assertEqual(report['total']['cost_usd'], 1.0 + 0.5 + 4.0 + 2.0 + 8.0 + 16.0 + 32.0 + 64.0 + 0.25 + 128.0)
        names = {chat.get('member_name') for chat in report['chats'] if chat['kind'] == 'direct'}
        self.assertEqual(names, {'Ann', 'Ben'})
        self.assertNotIn('A secret of Ben', json.dumps(report))


if __name__ == '__main__':
    unittest.main()
