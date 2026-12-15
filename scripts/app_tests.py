#!/usr/bin/env python3
"""Run the tests of the app, and run a test that failed once more, alone.

    cd exact && python3 ../scripts/app_tests.py           the job `app` of the check `tests`
    python3 scripts/app_tests.py --tests <file> -- <command>

The command is `bun exact.mjs test web`, which runs every test of `app.test.contract` and takes about 12 minutes on a
runner. Its runner has no way to choose tests by name, but it takes a file. So when at most `LIMIT` tests failed, this
script writes those tests to a file of their own (`target/again.test.contract`) and runs the command once more on that
file, which takes seconds.

- Every test passed the first time: the script exits 0 and says nothing more.
- Each test that failed passed alone: the script exits 0 and names the tests in a notice and in the summary of the job,
  so a test that fails now and then is seen and not hidden. Fix such a test: CONTRIBUTING.md, "Tests".
- A test failed twice, more than `LIMIT` tests failed, or the command failed and named no test (the build broke, the
  runner died): the script exits 1.

A test that fails only after another test passes alone, so the notice does not say why a test failed, only that it did.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys

COMMAND = ['bun', 'exact.mjs', 'test', 'web']
TESTS = 'app.test.contract'
# More failures than this is a broken change, not a test that fails now and then.
LIMIT = 5
RESULT = re.compile(r'^test "(.*)": (ok|FAIL)$')
HEAD = re.compile(r'^test "(.*)"(?: on [a-z]+)?$')


def results(lines: list[str]) -> dict[str, bool]:
    """Each test that the output names with `ok` or `FAIL`, and whether it passed."""
    found: dict[str, bool] = {}
    for line in lines:
        m = RESULT.match(line.rstrip('\n'))
        if m:
            found[m.group(1)] = m.group(2) == 'ok' and found.get(m.group(1), True)
    return found


def chosen(source: str, names: list[str]) -> str | None:
    """The tests of `names` as a test file, each with the comment above it. None when a name is no test of the file."""
    blocks: dict[str, list[str]] = {}
    comment: list[str] = []
    block: list[str] | None = None
    for line in source.splitlines():
        m = HEAD.match(line)
        if m:
            block = blocks.setdefault(m.group(1), comment + [line])
            comment = []
        elif line.startswith('//'):
            # A comment at the left edge is about the next test.
            block = None
            comment.append(line)
        elif block is not None:
            block.append(line)
        elif line.strip():
            # A line of the file itself (`size`, `epoch`): this script does not carry it over.
            return None
    if any(name not in blocks for name in names):
        return None
    return '\n\n'.join('\n'.join(blocks[name]).rstrip() for name in names) + '\n'


def run(command: list[str]) -> tuple[int, list[str]]:
    """Run the command and show what it prints as it prints it. Its exit code and its lines."""
    lines: list[str] = []
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace') as process:
        assert process.stdout is not None
        for line in process.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            lines.append(line)
    return process.returncode, lines


def escaped(text: str) -> str:
    """A text as the value of a workflow command."""
    return text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


def say(kind: str, title: str, text: str) -> None:
    print(f'::{kind} title={title}::{escaped(text)}', flush=True)
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as out:
            out.write(f'**{title}**\n\n{text}\n\n')


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--tests', default=TESTS, help='the file with every test')
    parser.add_argument('command', nargs='*', help='the command that runs the tests; it takes a test file as its last argument')
    args = parser.parse_args(argv)
    command = args.command or COMMAND

    code, lines = run(command)
    if code == 0:
        return 0
    failed = [name for name, passed in results(lines).items() if not passed]
    if not failed:
        say('error', 'The tests of the app did not run to their end', 'The command failed and named no test that failed. No test ran again.')
        return 1
    listed = '\n'.join(f'- {name}' for name in failed)
    if len(failed) > LIMIT:
        say('error', f'{len(failed)} tests of the app failed', f'{listed}\n\nNo test ran again: more than {LIMIT} failed.')
        return 1
    with open(args.tests, encoding='utf-8') as file:
        again = chosen(file.read(), failed)
    if again is None:
        say('error', 'Tests of the app failed', f'{listed}\n\nNo test ran again: {args.tests} does not have each of them as a test of its own.')
        return 1
    path = os.path.join(os.path.dirname(os.path.abspath(args.tests)), 'target', 'again.test.contract')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as file:
        file.write(again)
    print(f'\n{len(failed)} of the tests failed. Each runs once more, alone:\n{listed}\n', flush=True)

    code, lines = run(command + [path])
    second = results(lines)
    twice = [name for name in failed if not second.get(name, False)]
    if code != 0 or twice:
        say('error', 'Tests of the app failed twice', '\n'.join(f'- {name}' for name in twice) or 'The second run failed and named no test.')
        return 1
    say('notice', 'Tests of the app that failed once and passed alone',
        f'{listed}\n\nThe check passed, and each of these tests fails now and then or only after another test. Fix it: CONTRIBUTING.md, "Tests".')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
