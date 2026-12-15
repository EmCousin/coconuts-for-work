"""The run of the tests of the app that runs a failed test once more, alone (scripts/app_tests.py).

    python3 -m unittest scripts.tests.test_app_tests
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app_tests  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SOURCE = '''// The app boots.
test "the app opens"

// A chat, in two lines
// of comment.
test "a chat opens" on web
  size 390x844
  tap "chat"
  // A comment of a step.
  clock settle

  expect tree has "chat-input"

test "a page opens"
  tap "page"
'''
# A stand-in for the runner: it prints the lines of the first run, or with a test file the lines of the second run,
# and fails when one of them says FAIL or when the text asks for it.
FAKE = '''import sys
first, second = sys.argv[1], sys.argv[2]
text = second if sys.argv[-1].endswith('.test.contract') else first
print(text)
sys.exit(1 if 'FAIL' in text or 'broke' in text else 0)
'''


class AppTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.tests = os.path.join(self.dir.name, 'app.test.contract')
        Path(self.tests).write_text(SOURCE, encoding='utf-8')
        self.fake = os.path.join(self.dir.name, 'fake.py')
        Path(self.fake).write_text(FAKE, encoding='utf-8')
        self.summary = os.path.join(self.dir.name, 'summary.md')
        self.environ = dict(os.environ)
        os.environ['GITHUB_STEP_SUMMARY'] = self.summary
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.environ)))

    def run_with(self, first, second=''):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = app_tests.main(['--tests', self.tests, '--', sys.executable, self.fake, first, second])
        return code, out.getvalue()

    def again(self):
        return Path(self.dir.name, 'target', 'again.test.contract')

    def test_the_output_names_each_test_that_passed_or_failed(self):
        lines = ['test "a": ok\n', 'test "b": FAIL\n', '  b: line 3: expected testId "x" present\n',
                 'test "c": skipped on web (on ios)\n', 'test "says "hey"": FAIL\n', '2 passed, 2 failed\n']
        self.assertEqual(app_tests.results(lines), {'a': True, 'b': False, 'says "hey"': False})

    def test_a_chosen_test_comes_with_its_comment_and_its_steps(self):
        self.assertEqual(app_tests.chosen(SOURCE, ['a chat opens']), '''// A chat, in two lines
// of comment.
test "a chat opens" on web
  size 390x844
  tap "chat"
  // A comment of a step.
  clock settle

  expect tree has "chat-input"
''')
        self.assertEqual(app_tests.chosen(SOURCE, ['a page opens', 'the app opens']),
                         'test "a page opens"\n  tap "page"\n\n// The app boots.\ntest "the app opens"\n')

    def test_a_name_that_is_no_test_and_a_line_of_the_file_choose_nothing(self):
        self.assertIsNone(app_tests.chosen(SOURCE, ['a chat']))
        self.assertIsNone(app_tests.chosen('size 390x844\n\n' + SOURCE, ['the app opens']))

    def test_each_test_of_the_app_can_be_chosen(self):
        source = (ROOT / 'exact' / 'app.test.contract').read_text(encoding='utf-8')
        names = [m.group(1) for m in map(app_tests.HEAD.match, source.splitlines()) if m]
        self.assertGreater(len(names), 100)
        self.assertEqual(len(set(names)), len(names))
        again = app_tests.chosen(source, names)
        self.assertIsNotNone(again)
        # Every line of the file that is not blank is in the chosen tests, in its order.
        self.assertEqual([line for line in again.splitlines() if line.strip()], [line for line in source.splitlines() if line.strip()])

    def test_a_run_that_passes_runs_once(self):
        code, out = self.run_with('test "the app opens": ok\n1 passed, 0 failed')
        self.assertEqual(code, 0)
        self.assertNotIn('::', out)
        self.assertFalse(self.again().exists())

    def test_a_test_that_failed_once_and_passed_alone_passes_with_a_notice(self):
        code, out = self.run_with('test "the app opens": ok\ntest "a chat opens": FAIL\n1 passed, 1 failed', 'test "a chat opens": ok\n1 passed, 0 failed')
        self.assertEqual(code, 0)
        self.assertIn('::notice title=Tests of the app that failed once and passed alone::- a chat opens%0A', out)
        self.assertIn('- a chat opens', Path(self.summary).read_text(encoding='utf-8'))
        self.assertEqual(self.again().read_text(encoding='utf-8'), app_tests.chosen(SOURCE, ['a chat opens']))

    def test_a_test_that_failed_twice_fails(self):
        code, out = self.run_with('test "a chat opens": FAIL\ntest "a page opens": FAIL', 'test "a chat opens": ok\ntest "a page opens": FAIL')
        self.assertEqual(code, 1)
        self.assertIn('::error title=Tests of the app failed twice::- a page opens', out)
        self.assertNotIn('::notice', out)

    def test_a_second_run_that_does_not_name_the_test_fails(self):
        code, out = self.run_with('test "a chat opens": FAIL', 'the build broke')
        self.assertEqual(code, 1)
        self.assertIn('::error title=Tests of the app failed twice::- a chat opens', out)
        code, out = self.run_with('test "a chat opens": FAIL', '0 passed, 0 failed')
        self.assertEqual(code, 1)

    def test_a_run_that_failed_and_named_no_test_fails_at_once(self):
        code, out = self.run_with('the build broke')
        self.assertEqual(code, 1)
        self.assertIn('::error title=The tests of the app did not run to their end::', out)
        self.assertFalse(self.again().exists())

    def test_more_failures_than_the_limit_run_nothing_again(self):
        first = '\n'.join(f'test "test {n}": FAIL' for n in range(app_tests.LIMIT + 1))
        code, out = self.run_with(first, 'test "test 0": ok')
        self.assertEqual(code, 1)
        self.assertIn(f'::error title={app_tests.LIMIT + 1} tests of the app failed::', out)
        self.assertFalse(self.again().exists())

    def test_a_failed_test_that_the_file_does_not_have_runs_nothing_again(self):
        code, out = self.run_with('test "another test": FAIL', 'test "another test": ok')
        self.assertEqual(code, 1)
        self.assertIn('::error title=Tests of the app failed::- another test', out)


if __name__ == '__main__':
    unittest.main()
