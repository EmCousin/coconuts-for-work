import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend'))

from coconut.push_relay import agent_text, body_text  # noqa: E402


class AgentText(unittest.TestCase):
    def test_a_whole_document_says_its_title(self):
        self.assertEqual(agent_text('<!doctype html><html><head><title>Refunds</title></head><body></body></html>'),
                         'Refunds')

    def test_html_marks_become_plain_lines(self):
        text = ('<p>Refunds are <b>down</b> this week.</p><ul><li>Charged twice: <i>fixed</i></li>'
                '<li>See <a href="https://example.com">the report</a> &amp; more</li></ul>')
        self.assertEqual(body_text(agent_text(text)),
                         'Refunds are down this week.\n\n• Charged twice: fixed\n• See the report & more')

    def test_markdown_stays_as_written(self):
        self.assertEqual(agent_text('Two: **Studio A** and 3 < 4'), 'Two: **Studio A** and 3 < 4')


if __name__ == '__main__':
    unittest.main()
