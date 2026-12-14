"""The check that keeps the company out of this repository (scripts/generic_check.py)."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import generic_check  # noqa: E402


class GenericCheck(unittest.TestCase):
    def flagged(self, line):
        return [word for _, word, _ in generic_check.findings(line)]

    def test_a_line_that_names_the_company_fails(self):
        self.assertEqual(self.flagged('Gumroad pays sellers on Friday.'), ['Gumroad'])
        self.assertEqual(self.flagged('ask gumclaw'), ['gumclaw'])
        self.assertEqual(self.flagged('Sahil, 2026-12-02: make it so'), ['Sahil'])
        self.assertEqual(self.flagged('see antiwork/gumroad#9319'), ['antiwork'])
        self.assertEqual(self.flagged('see antiwork/gumroad-private#1'), ['antiwork'])

    def test_a_structural_use_passes(self):
        for line in ('https://github.com/antiwork/coconuts-for-work/pull/1 and antiwork/coconut#2',
                     'git clone https://github.com/slavingia/mote', '/VISION.md @slavingia',
                     'Copyright (c) Gumroad, Inc.'):
            self.assertEqual(self.flagged(line), [], line)

    def test_no_value_of_a_deployment_is_an_allowed_use(self):
        # A bundle id, a host and an address of one company come from its company file (docs/company.md).
        for line in ('bundle com.gumroad.coconut.share and group.com.gumroad.coconut',
                     'https://coconut-push.gumroad.workers.dev/v1/review/health',
                     'zone_name = "gumroad.com"', 'mail support@gumroad.com',
                     'The downloaded app is not signed by Gumroad.'):
            self.assertEqual([word.lower() for word in self.flagged(line)], ['gumroad'], line)
            for name in ('docs/exact.md', 'mac/Sources/CoconutKit/Install.swift', 'updates/install.sh', 'README.md'):
                self.assertEqual(len(generic_check.findings(line, name)), 1, f'{name}: {line}')

    def test_an_allowed_use_does_not_hide_another_word_of_the_line(self):
        self.assertEqual(self.flagged('antiwork/coconuts-for-work is the app of Gumroad'), ['Gumroad'])
        self.assertEqual(self.flagged('antiwork/coconut-internal'), ['antiwork'])

    def test_the_number_of_the_line_is_reported(self):
        self.assertEqual(generic_check.findings('one\ntwo\nfor Antiwork\n')[0][0], 3)

    def test_each_allowed_use_has_a_reason_and_a_valid_pattern(self):
        for name, pattern, reason, files in generic_check.ALLOWED:
            re.compile(pattern)
            self.assertTrue(name and len(reason) > 20, name)
            self.assertTrue(files, name)

    def test_an_allowed_use_passes_only_in_its_files(self):
        line = 'Copyright (c) 2026 Gumroad, Inc.'
        self.assertEqual(generic_check.findings(line, 'LICENSE.md'), [])
        for name in ('relay/wrangler.toml', '.github/workflows/exact-testflight.yml', 'exact/app.json', 'LICENSE.md.txt'):
            self.assertEqual([word for _, word, _ in generic_check.findings(line, name)], ['Gumroad'], name)
        self.assertEqual(generic_check.findings('/VISION.md @slavingia', '.github/CODEOWNERS'), [])
        self.assertEqual(len(generic_check.findings('/VISION.md @slavingia', 'README.md')), 1)

    def test_each_file_of_an_allowed_use_still_has_it(self):
        # A list only gets shorter: a file that no longer has the use leaves the list in the same change.
        tracked = generic_check._files(False)
        for name, pattern, _, files in generic_check.ALLOWED:
            for file in files:
                texts = [generic_check._text(path, False) or '' for path in tracked
                         if path == file or (file.endswith('/') and path.startswith(file))]
                self.assertTrue(any(re.search(pattern, text, re.IGNORECASE) for text in texts), f'{name}: {file}')

    def test_the_repository_passes(self):
        self.assertEqual(generic_check.main([]), 0)


if __name__ == '__main__':
    unittest.main()
