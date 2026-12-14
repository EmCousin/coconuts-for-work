"""The review access in scripts/appstore.py: the sign-in information of the listing, and the stop of a submission while
the review Mac is offline. App Store Connect and the relay are fakes.

    python3 -m unittest discover -s scripts/tests
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import contextlib
import io
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# The example company, also on a Mac with the company file of a deployment (docs/company.md).
os.environ['COCONUTS_COMPANY'] = str(Path(__file__).resolve().parents[2] / 'company.example.json')
import appstore  # noqa: E402

PASSWORD = 'four plain review words'


class FakeApi:
    """App Store Connect with one version that can change, its review detail and the one of TestFlight."""

    def __init__(self, store=None, beta=None):
        self.details = {'store': {'id': 'store', 'attributes': store if store is not None else {'notes': 'old'}},
                        'beta': {'id': 'beta', 'attributes': beta if beta is not None else {'notes': 'old'}}}
        self.calls = []
        self.patch_status = 200
        self.made = 0.0

    def get(self, path, quiet=False):
        self.calls.append(('GET', path, None, quiet))
        if path.endswith('/appStoreReviewDetail'):
            return {'data': self.details['store']}
        if path.endswith('/betaAppReviewDetail'):
            return {'data': self.details['beta']}
        return {}

    def all(self, path):
        self.calls.append(('GET', path, None, False))
        if '/appStoreVersions' in path and 'Localizations' not in path:
            return [{'id': 'v1', 'attributes': {'appStoreState': 'PREPARE_FOR_SUBMISSION', 'versionString': '1.0'}}]
        return []

    def call(self, method, path, body=None, quiet=False):
        self.calls.append((method, path, body, quiet))
        if method == 'PATCH' and self.patch_status == 200:
            kind = 'store' if path.startswith('/appStoreReviewDetails/') else 'beta'
            self.details[kind]['attributes'].update(body['data']['attributes'])
        return (self.patch_status if method == 'PATCH' else 500), {'errors': [{'detail': f'echo {PASSWORD}'}]}

    def writes(self):
        return [call for call in self.calls if call[0] != 'GET']


class Health(BaseHTTPRequestHandler):
    answer = (200, {'ok': True, 'seen': 1, 'age': 3})

    def log_message(self, *words):
        pass

    def do_GET(self):
        status, body = self.answer
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ReviewAccessTest(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(('127.0.0.1', 0), Health)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Health.answer = (200, {'ok': True, 'seen': 1, 'age': 3})
        self.environment({'REVIEW_HEALTH_URL': f'http://127.0.0.1:{server.server_address[1]}/v1/review/health',
                          appstore.DEMO_NAME: None, appstore.DEMO_PASSWORD: None})
        self.output = self.enterContext(contextlib.redirect_stdout(io.StringIO()))

    def environment(self, values):
        for name, value in values.items():
            self.addCleanup(os.environ.__setitem__, name, os.environ[name]) if name in os.environ else \
                self.addCleanup(os.environ.pop, name, None)
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    # The listing.

    def test_the_listing_file_has_no_sign_in_information(self):
        text = appstore.LISTING.read_text()
        self.assertEqual(set(json.loads(text)) - set(appstore.LISTING_LIMITS), set())
        self.assertNotIn('demoAccount', text)
        self.assertIn('https://coconuts.acme.example/review', json.loads(text)['reviewNotes'])
        self.assertEqual(json.loads(text)['reviewNotes'], json.loads(text)['testflightReviewNotes'])
        self.assertNotIn('Try the demo', text)

    def test_listing_writes_the_sign_in_information_from_the_environment_and_prints_no_value(self):
        self.environment({appstore.DEMO_NAME: 'review', appstore.DEMO_PASSWORD: PASSWORD})
        api = FakeApi()
        appstore.listing(api)
        wanted = {'demoAccountRequired': True, 'demoAccountName': 'review', 'demoAccountPassword': PASSWORD}
        for kind in ('store', 'beta'):
            values = api.details[kind]['attributes']
            self.assertEqual({key: values.get(key) for key in wanted}, wanted)
            self.assertEqual(values['notes'], json.loads(appstore.LISTING.read_text())['reviewNotes'])
        # The call with the password prints no error of App Store Connect.
        secret = [call for call in api.writes() if 'demoAccountPassword' in call[2]['data']['attributes']]
        self.assertEqual([(call[1], call[3]) for call in secret],
                         [('/appStoreReviewDetails/store', True), ('/betaAppReviewDetails/beta', True)])
        self.assertNotIn(PASSWORD, self.output.getvalue())
        self.assertIn('review sign-in information: wrote demoAccountName, demoAccountPassword, demoAccountRequired.',
                      self.output.getvalue())
        # A second run writes nothing.
        before = len(api.writes())
        appstore.listing(api)
        self.assertEqual(len(api.writes()), before)

    def test_listing_without_the_variables_leaves_the_sign_in_information(self):
        for values in ({}, {appstore.DEMO_NAME: 'review'}, {appstore.DEMO_PASSWORD: PASSWORD}):
            self.environment({appstore.DEMO_NAME: None, appstore.DEMO_PASSWORD: None, **values})
            api = FakeApi()
            appstore.listing(api)
            self.assertTrue(all('demoAccountName' not in call[2]['data']['attributes'] for call in api.writes()))
            self.assertNotIn('demoAccountName', api.details['store']['attributes'])
        self.assertIn('::warning::APP_REVIEW_DEMO_NAME and APP_REVIEW_DEMO_PASSWORD are not both set', self.output.getvalue())

    def test_a_refused_sign_in_write_prints_only_the_status(self):
        self.environment({appstore.DEMO_NAME: 'review', appstore.DEMO_PASSWORD: PASSWORD})
        api = FakeApi(store={'notes': json.loads(appstore.LISTING.read_text())['reviewNotes']})
        api.patch_status = 409
        with self.assertRaises(SystemExit) as stopped:
            appstore.listing(api)
        self.assertEqual(str(stopped.exception), 'review sign-in information: App Store Connect kept the old values (409).')
        self.assertNotIn(PASSWORD, self.output.getvalue())

    def test_status_names_the_two_fields_without_their_values(self):
        line = appstore.filled({'demoAccountName': 'review', 'demoAccountPassword': PASSWORD, 'notes': ''},
                               ['notes', 'demoAccountName', 'demoAccountPassword'])
        self.assertEqual(line, 'notes=missing, demoAccountName=set, demoAccountPassword=set')

    # The stop of a submission.

    SET = {'demoAccountRequired': True, 'demoAccountName': 'review', 'demoAccountPassword': PASSWORD}

    def test_the_health_of_the_review_mac(self):
        self.assertIsNone(appstore.review_mac_problem())
        for answer, words in (((200, {'ok': False, 'seen': 1, 'age': 400}), 'last asked the relay for work 400 seconds ago'),
                              ((200, {'ok': False, 'seen': None, 'age': None}), 'never asked the relay'),
                              ((503, {'error': 'off'}), 'answered 503'), ((404, b''), 'answered 404'),
                              ((200, b'not json'), 'gave no answer'), ((200, [1]), 'never asked')):
            Health.answer = answer
            self.assertIn(words, appstore.review_mac_problem())
        self.environment({'REVIEW_HEALTH_URL': 'http://127.0.0.1:1/v1/review/health'})
        self.assertIn('gave no answer', appstore.review_mac_problem())

    def test_submit_sends_nothing_while_the_review_mac_is_offline(self):
        Health.answer = (200, {'ok': False, 'seen': 1, 'age': 400})
        api = FakeApi(store=dict(self.SET))
        with self.assertRaisesRegex(SystemExit, '400 seconds ago.*Nothing was sent'):
            appstore.submit(api, None)
        self.assertEqual(api.writes(), [])
        # A routine waits without an error.
        appstore.submit(api, None, wait=True)
        self.assertEqual(api.writes(), [])
        self.assertIn('Waiting: The review Mac last asked', self.output.getvalue())

    def test_submit_sends_nothing_without_the_sign_in_information(self):
        for store in ({}, {'demoAccountRequired': False, 'demoAccountName': 'review', 'demoAccountPassword': PASSWORD},
                      {'demoAccountRequired': True, 'demoAccountName': 'review', 'demoAccountPassword': ''},
                      {'demoAccountRequired': True, 'demoAccountName': '', 'demoAccountPassword': PASSWORD}):
            api = FakeApi(store=store)
            with self.assertRaisesRegex(SystemExit, 'has no sign-in information for App Review'):
                appstore.submit(api, None)
            self.assertEqual(api.writes(), [])
        self.assertNotIn(PASSWORD, self.output.getvalue())

    def test_submit_goes_on_when_the_review_mac_is_online(self):
        api = FakeApi(store=dict(self.SET))
        # The fake has no build, so the run stops at the first step after the check.
        with self.assertRaises(SystemExit) as stopped:
            appstore.submit(api, None)
        self.assertNotIn('review', str(stopped.exception).lower().replace('app review', ''))
        self.assertIn('The review Mac is online', self.output.getvalue())

    def test_public_testflight_sends_nothing_while_the_review_mac_is_offline(self):
        Health.answer = (503, {'error': 'off'})
        api = FakeApi(beta=dict(self.SET))
        with self.assertRaisesRegex(SystemExit, 'answered 503.*Nothing was sent'):
            appstore.public_testflight(api, 315)
        api = FakeApi(beta={})
        with self.assertRaisesRegex(SystemExit, 'TestFlight has no sign-in information'):
            appstore.public_testflight(api, 315)
        self.assertEqual(api.writes(), [])


if __name__ == '__main__':
    unittest.main()
