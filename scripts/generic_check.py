#!/usr/bin/env python3
"""Keep this repository about Coconuts, not about the company that makes it.

Coconuts for Work is a product for any business. What is specific to Gumroad or Antiwork (their people, their agents,
their customers, their numbers, their internal issues) lives in their own repositories, not here. This check reads
each tracked text file and fails on a line that has one of WORDS outside of an allowed use.

An allowed use is structural: an identifier that the product needs in order to build, ship or be found. ALLOWED lists
each one with its reason. A new kind of use needs a new entry there, in a pull request that says why: do not widen
an entry to make a line pass. Write "the owner" for the person who decides, "Acme" for a company in an example, and
"Juno" for an agent in an example.

    python3 scripts/generic_check.py            every tracked file
    python3 scripts/generic_check.py --staged   the staged content of the files of the next commit (the pre-commit hook)
"""
from __future__ import annotations

import re
import subprocess
import sys

# The words of the company: its names, its agent and its people.
WORDS = ('gumroad', 'antiwork', 'gumclaw', 'slavingia', 'sahil')

# Each allowed use: a name, a pattern, why the product needs it, and the files where it may stand (a path, or a folder
# that ends with a slash). The check removes each match from a line of such a file and then looks for WORDS in what is
# left. The values of a deployment now come from a company file (scripts/company.py, docs/company.md), so the lists of
# files only get shorter: a file that reads the company file leaves its list, and no new file joins one.
ALLOWED = (
    ('bundle-id', r'(?:group\.)?com\.gumroad\.coconut[\w.-]*',
     'The bundle IDs and the App Group of the apps, where a file does not read the company file yet.',
     ('docs/exact.md', 'docs/install-and-update.md', 'docs/iphone-install.md', 'docs/relay-transport.md',
      'docs/review-instance.md', 'exact/google-services.json', 'mac/',
      'scripts/deploy.py', 'scripts/host.py', 'scripts/mac_app.py', 'scripts/tunnel-sidecar.swift', 'scripts/tunnel.py',
      'updates/install.sh')),
    ('service-host', r'[\w-]+\.gumroad\.workers\.dev',
     'The hosts of the relay and of the updates, where a file does not read the company file yet.',
     ('README.md', 'backend/coconut/push_relay.py', 'docs/install-and-update.md', 'docs/review-instance.md',
      'exact/app.test.contract', 'exact/app.ts', 'mac/README.md', 'review/desk.example.json', 'scripts/appstore.py',
      'scripts/mac_app.py', 'scripts/review_desk.py', 'scripts/tunnel.py', 'skills/coconut/references/pairing.md',
      'updates/README.md', 'updates/install.sh')),
    ('domain', r'(?:[\w-]+\.)*gumroad\.com',
     'A web address or a mail address of the publisher, where a file does not read the company file yet.',
     ('app-store/listing.json', 'docs/install-and-update.md', 'docs/review-instance.md', 'docs/team-log.md',
      'scripts/tests/test_appstore_review.py', 'site/privacy.html', 'tunnel/TeamLog.swift')),
    ('repository', r'antiwork/(?:coconuts-for-work|coconut|exact\w*)(?![\w-])',
     'This repository, under its name of today and its name of before, and the Exact toolchain.',
     ('.github/exact-patches/', '.github/pull_request_template.md', 'docs/review-instance.md', 'site/index.html',
      'skills/coconut/references/app-changes.md')),
    ('harness', r'slavingia/mote',
     'The repository of the mote harness, which the installer vendors.',
     ('backend/coconut/runner/mote.py', 'scripts/vendor_mote.py')),
    ('code-owner', r'@slavingia',
     'The code owner of the direction (.github/CODEOWNERS).',
     ('.github/CODEOWNERS',)),
    ('publisher', r"Gumroad, Inc\.?|Gumroad's team|signed by Gumroad",
     'The legal publisher: the license, and the signing team that the installer checks.',
     ('LICENSE.md', 'docs/iphone-install.md', 'updates/install.sh')),
    ('rule', r'specific to Gumroad or Antiwork',
     'The sentence of CONTRIBUTING.md and AGENTS.md that states this rule.',
     ('AGENTS.md', 'CONTRIBUTING.md')),
)

# Files that the check does not read: the check and its test name the words, and vendored code is not ours.
SKIP = ('scripts/generic_check.py', 'scripts/tests/test_generic_check.py', 'vendor/', 'exact/node_modules/')

_WORDS = re.compile('|'.join(WORDS), re.IGNORECASE)


def _allowed(name: str | None) -> re.Pattern | None:
    """The allowed uses of the file `name`, as one pattern. Without a name, each allowed use."""
    patterns = [pattern for _, pattern, _, files in ALLOWED
                if name is None or any(name == file or (file.endswith('/') and name.startswith(file)) for file in files)]
    return re.compile('|'.join(f'(?:{pattern})' for pattern in patterns), re.IGNORECASE) if patterns else None


def findings(text: str, name: str | None = None) -> list[tuple[int, str, str]]:
    """Each line of `text` with a word outside of an allowed use of the file `name`: its number, the word, and the
    line."""
    allowed = _allowed(name)
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if _WORDS.search(line):
            word = _WORDS.search(allowed.sub(' ', line) if allowed else line)
            if word:
                found.append((number, word.group(0), line.strip()))
    return found


def _git(*arguments: str) -> bytes:
    return subprocess.run(['git', *arguments], check=True, capture_output=True).stdout


def _files(staged: bool) -> list[str]:
    names = (_git('diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z') if staged
             else _git('ls-files', '-z')).decode().split('\0')
    return [name for name in names if name and not name.startswith(SKIP)]


def _text(name: str, staged: bool) -> str | None:
    """The content of a file, or None for one that is not text (a picture, an archive) or is gone."""
    try:
        data = _git('show', f':{name}') if staged else open(name, 'rb').read()
    except (OSError, subprocess.CalledProcessError):
        return None
    if b'\0' in data[:8192]:
        return None
    return data.decode('utf-8', 'replace')


def main(arguments: list[str]) -> int:
    staged = arguments == ['--staged']
    if arguments and not staged:
        print(__doc__)
        return 64
    failed = 0
    for name in _files(staged):
        text = _text(name, staged)
        for number, word, line in findings(text, name) if text else ():
            failed += 1
            print(f'{name}:{number}: "{word}" is specific to the company: {line[:160]}')
    if failed:
        print(f'\n{failed} line(s) name the company outside of an allowed use (scripts/generic_check.py, ALLOWED).\n'
              'Coconuts for Work is for any business. Write "the owner", "Acme" or "Juno" in its place, or move the '
              'text to a repository of the company.')
        return 1
    print('Nothing here is specific to the company.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
