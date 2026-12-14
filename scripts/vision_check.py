#!/usr/bin/env python3
"""Check that the direction of Coconuts (VISION.md) is unchanged, and that each place that reminds of it still does.

    python3 scripts/vision_check.py

Only the owner changes VISION.md and the hash below (.github/CODEOWNERS). The check has no network and no secrets.
"""
from pathlib import Path
import hashlib
import sys

ROOT = Path(__file__).resolve().parent.parent
# The sha256 of VISION.md as the owner set it on 2026-12-10, with what the owner decided by 2026-12-13, and with the word company in
# place of space (the owner, 2026-12-13).
VISION_SHA256 = '12adb39c68690f4c48b2e6da6148ed7db2aef37851d733edd486aa8f9b0d5b28'
SENTENCE = ('Coconuts is the app to run your business on GitHub, in a natural way, with an agent built in. Next comes a '
            'GitHub alternative for businesses: code, accounting and support. It is not a consumer tool.')
REMINDERS = ('VISION.md', 'README.md', 'AGENTS.md', 'CONTRIBUTING.md', '.github/pull_request_template.md',
             'skills/coconut/SKILL.md')
OWNED = ('/VISION.md', '/scripts/vision_check.py', '/.github/workflows/vision.yml', '/.github/CODEOWNERS')


def faults() -> list[str]:
    found = []
    vision = ROOT / 'VISION.md'
    if not vision.is_file():
        return ['VISION.md is missing. Only the owner changes the direction.']
    if hashlib.sha256(vision.read_bytes()).hexdigest() != VISION_SHA256:
        found.append('VISION.md differs from the direction that the owner set. Only the owner changes it: take the '
                     'change back, or ask the owner.')
    for name in REMINDERS:
        file = ROOT / name
        # A line break in a paragraph is not a change of the sentence.
        text = ' '.join(file.read_text(encoding='utf-8').split()) if file.is_file() else ''
        if SENTENCE not in text:
            found.append(f'{name} does not have the sentence of VISION.md. Put it back as it is in VISION.md.')
    owners = ROOT / '.github/CODEOWNERS'
    lines = owners.read_text(encoding='utf-8').splitlines() if owners.is_file() else []
    for path in OWNED:
        if not any(line.split()[:1] == [path] and len(line.split()) > 1 for line in lines):
            found.append(f'.github/CODEOWNERS gives {path} to nobody. The owner owns it.')
    return found


if __name__ == '__main__':
    problems = faults()
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        sys.exit(1)
    print('The direction is unchanged, and each reminder has it.')
