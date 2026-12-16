"""End to end: the service takes the relay of a new company from the company file of its deployment (docs/company.md),
and a service without a company file is the example company and says so.

Each test starts its own scratch service (e2e_support.py). The relay of a company file is an HTTPS host, so no test
reaches one. A company file may also name a relay on this Mac, as a preview does, so the stand-in relay of the test
is the relay of the file, and the test reads where the new company went.
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from e2e_support import BACKEND, ROOT, Refused, Scratch, request  # noqa: E402
sys.path.insert(0, str(BACKEND))
from coconut.service_base import ServiceError  # noqa: E402
from coconut.team_phones import phone_pairing  # noqa: E402

EXAMPLE = json.loads((ROOT / 'company.example.json').read_text())


class CompanyFile(unittest.TestCase):
    def start(self, scratch: Scratch) -> Scratch:
        self.addCleanup(scratch.stop)
        return scratch.start()

    def refused(self, scratch: Scratch) -> None:
        """Ask for a new company with no relay in the request, as `coconuts company create <name>` does. The relay of
        the service does not exist, so the service makes no company."""
        with self.assertRaises(Refused) as refused:
            scratch.mac('POST', '/v1/team/rooms', {'name': 'Acme', 'member_name': 'Ann'})
        self.assertEqual(refused.exception.status, 503)
        self.assertEqual(scratch.mac('GET', '/v1/team/rooms')['rooms'], [])

    def test_a_service_with_a_company_file_makes_a_new_company_on_the_relay_of_that_file(self):
        scratch = self.start(Scratch({'relay': {'url': Scratch.STAND_IN, 'public_pages_domain': 'pages.one.invalid'}}))
        self.assertIn(f'company.json. The relay is {scratch.relay.url}.', scratch.log())
        self.assertIn('The company file is ', scratch.log())
        # No relay in the request: the service asks the relay of its company file, and the company is there.
        room = scratch.mac('POST', '/v1/team/rooms', {'name': 'Acme', 'member_name': 'Ann'})['room']
        self.assertEqual(room['relay'], scratch.relay.url)
        self.assertIn(room['room'], scratch.relay.rooms)
        self.assertNotIn('acme.example', scratch.log())

    def test_a_company_file_with_a_host_gives_that_host(self):
        scratch = self.start(Scratch({'relay': {'url': 'https://relay.one.invalid', 'public_pages_domain': 'pages.one.invalid'}}))
        self.assertIn('The relay is https://relay.one.invalid.', scratch.log())
        self.refused(scratch)

    def test_a_service_with_no_company_file_is_the_example_company_and_says_so(self):
        scratch = self.start(Scratch())
        self.assertIn('No company file: this is the example company of company.example.json', scratch.log())
        self.assertIn(f'The relay is {EXAMPLE["relay"]["url"]}, which reaches no service.', scratch.log())
        self.refused(scratch)

    def test_an_install_from_before_the_company_file_keeps_the_relay_of_its_saved_route(self):
        """A Mac that was installed before the company file has a route on the relay of its deployment. Until its
        first update brings the file, that relay stays its relay: a new company goes there."""
        scratch = Scratch()
        scratch.relay_first()
        (scratch.data / 'tunnel').mkdir(parents=True, mode=0o700)
        (scratch.data / 'tunnel/route.json').write_text(json.dumps({'relay': scratch.relay.url, 'route': 'a' * 64}))
        self.start(scratch)
        self.assertIn(f'The relay is the one of the saved route of this Mac, {scratch.relay.url}.', scratch.log())
        room = scratch.mac('POST', '/v1/team/rooms', {'name': 'Acme', 'member_name': 'Ann'})['room']
        self.assertEqual(room['relay'], scratch.relay.url)
        self.assertIn(room['room'], scratch.relay.rooms)

    def test_local_company_needs_no_helper_or_relay(self):
        class WithoutHelper(Scratch):
            def listening(self):
                self.environment.pop('COCONUT_TEAM_HELPER')
                return super().listening()

        scratch = self.start(WithoutHelper())
        self.assertFalse(scratch.mac('GET', '/v1/team/rooms')['helper'])
        room = scratch.mac('POST', '/v1/team/rooms', {'name': 'Acme', 'local': True})['room']
        self.assertTrue(room['local'])
        self.assertFalse(room['can_invite'])
        self.assertEqual(room['members'][0]['member'], room['admin'])
        path = f"/v1/team/rooms/{room['room']}"
        self.assertEqual(scratch.mac_status('POST', path + '/invites', {}), 409)
        changed = scratch.mac('PATCH', path, {'member_name': 'Ann'})['room']
        self.assertEqual(changed['members'][0]['name'], 'Ann')
        synced = scratch.mac('POST', '/v1/team/sync', {})['rooms'][0]
        self.assertIsNone(synced['sync']['error'])
        self.assertFalse(synced['sync']['socket'])
        self.assertFalse(scratch.relay.rooms)
        self.assertTrue(scratch.mac('DELETE', path)['left'])

    def test_mixed_companies_keep_pairing_explicit_and_browser_uses_no_relay_slot(self):
        scratch = self.start(Scratch())
        scratch.company()
        phone = scratch.pair('Ann')
        local = scratch.mac('POST', '/v1/team/rooms', {'name': 'Juno', 'local': True})['room']
        with self.assertRaisesRegex(ServiceError, 'more than one active company'):
            phone_pairing(scratch.data, 'Lin')
        with self.assertRaisesRegex(ServiceError, 'opened in the browser'):
            phone_pairing(scratch.data, 'Lin', local['room'])
        peers = scratch.data / 'tunnel' / 'peers.json'
        peers.parent.mkdir(exist_ok=True)
        peers.write_text(json.dumps([{'key': phone.peer, 'created': '0'}]
                                    + [{'key': f'{i:064x}', 'created': str(i)} for i in range(2, 32)]))
        code, _, _ = phone_pairing(scratch.data, 'Lin', local['room'], local_browser=True)
        peer = 'ff' * 32
        paired = request(scratch.tunnel_port, 'POST', '/v1/pair', {'code': code, 'device_name': 'Browser'},
                         {'X-Coconut-Peer': peer})
        state = request(scratch.tunnel_port, 'GET', '/v1/state',
                        headers={'Authorization': f"Bearer {paired['token']}", 'X-Coconut-Peer': peer})
        self.assertEqual(state['space_name'], 'Juno')


if __name__ == '__main__':
    unittest.main()
