"""The local browser only forwards GitHub calls for the selected repository."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

SOURCE = Path(__file__).resolve().parents[2] / 'linux/local-ui.py'
SPEC = importlib.util.spec_from_file_location('linux_local_ui', SOURCE)
UI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(UI)


class LocalGithubTest(unittest.TestCase):
    def setUp(self):
        self.session = SimpleNamespace(repo='example/one', repo_path='/repos/example/one')
        self.session.github = lambda method, path, body=None: (method, path, body)

    def github(self, method, path, body=None):
        return UI.LocalUI.github_request(self.session, method, urlsplit('/local/github' + path), body)

    def test_inbox_search_only_uses_the_selected_repo(self):
        query = 'is:open assignee:@me archived:false'
        _, path, _ = self.github('GET', '/search/issues?' + urlencode({'q': query}))
        self.assertEqual(parse_qs(urlsplit(path).query)['q'], [query + ' repo:example/one'])
        with self.assertRaises(ValueError):
            self.github('GET', '/search/issues?' + urlencode({'q': query + ' repo:example/other'}))

    def test_issue_routes_cannot_leave_the_selected_repo(self):
        method, path, body = self.github('POST', '/repos/EXAMPLE/ONE/issues/5/comments', b'{}')
        self.assertEqual((method, path, body), ('POST', '/repos/example/one/issues/5/comments', b'{}'))
        for path in ('/repos/example/other/issues/5/comments', '/repos/example/one/../other/issues/5/comments'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.github('POST', path, b'{}')

    def test_graphql_only_accepts_the_pull_query_for_the_selected_repo(self):
        pull = dict(query=UI.PULL_QUERY, variables=dict(owner='example', name='one', number=2))
        self.assertEqual(self.github('POST', '/graphql', json.dumps(pull))[1], '/graphql')
        with self.assertRaises(ValueError):
            self.github('POST', '/graphql', json.dumps(dict(pull, query='query { viewer { login } }')))
        pull['variables']['name'] = 'other'
        with self.assertRaises(ValueError):
            self.github('POST', '/graphql', json.dumps(pull))
