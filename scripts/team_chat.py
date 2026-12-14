#!/usr/bin/env python3
"""Let an agent of this Mac answer in its direct chats, or stop it: `coconuts agent connect-chat` and `disconnect-chat`.

    python3 scripts/team_chat.py connect <agent> [--confirm] [--json]
    python3 scripts/team_chat.py disconnect <agent> [--json]

`connect` without `--confirm` changes nothing: it prints what it would do and the command that does it. With
`--confirm` it sets `chat` on the record of the agent in the service, so the service gives the turns of the team chat
to the harness of the agent, which polls the bridge of the service (`<data>/gateway/bridge.json`). `disconnect` sets
`chat` to false, so no new turn starts. Both commands are safe to repeat, and neither starts or stops a harness.

With `--json`, the output is one JSON object: `agent` with the ID and the name, `connected` (whether the agent answers
in its chats now), `changed` (whether this run changed that), and for a `connect` without `--confirm` the `command`
that makes the change. A refusal prints no JSON: its line goes to standard error, with status 1.

The data folder of an old full install refuses both.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
from shlex import quote as quoted
import sys
import time
import urllib.error
import urllib.request

import host

# A second command for the same agent waits this long, then changes nothing.
LOCK_SECONDS = 10
FULL_MAC = ('This data folder belongs to an old full Coconuts install, so no agent answers in a company here. Start the '
            'Coconuts service once in a new data folder.')
# Requests go to loopback only, never through a proxy from the environment.
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Stop(Exception):
    """A line for the operator, and the end of the command with status 1."""


def call(data: Path, method: str, path: str, body: dict | None = None) -> dict:
    """One request to the team routes of the service, with the token of the bridge file."""
    try:
        bridge = json.loads((data / 'gateway/bridge.json').read_text())
    except (OSError, ValueError):
        raise Stop('The Coconuts service did not start yet. Run coconuts status, then try again.') from None
    request = urllib.request.Request(bridge['url'] + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={'Authorization': 'Bearer ' + bridge['token'],
                                              'Content-Type': 'application/json'})
    try:
        with OPENER.open(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        try:
            text = json.loads(error.read()).get('error')
        except ValueError:
            text = None
        raise Stop(text or f'The Coconuts service answered {error.code}.') from None
    except OSError:
        raise Stop('The Coconuts service does not answer. Run coconuts status, then try again.') from None


def find_bot(data: Path, argument: str) -> dict:
    """The bot with this ID, else with this name. Case does not matter."""
    bots = call(data, 'GET', '/v1/team/bots')['bots']
    found = [bot for bot in bots if bot['id'] == argument] or [
        bot for bot in bots if bot['name'].casefold() == argument.casefold()]
    if len(found) != 1:
        names = ', '.join(bot['name'] for bot in bots) or 'none'
        raise Stop(f'This Mac has no agent with the name or ID "{argument}". The agents of this Mac: {names}.')
    return found[0]


def report(bot: dict, connected: bool, command: str | None = None) -> dict:
    """What `--json` prints: the agent, whether it answers in its chats now, and whether this run changed that."""
    answer = {'agent': {'id': bot['id'], 'name': bot['name']}, 'connected': connected,
              'changed': connected != bool(bot.get('chat'))}
    return dict(answer, command=command) if command else answer


def connect(data: Path, argument: str, confirm: bool) -> tuple[list[str], dict]:
    """The lines for a person, and the report of `--json`."""
    bot = find_bot(data, argument)
    name = bot['name']
    command = f'coconuts agent connect-chat {quoted(name)} --confirm'
    who = f'Then {name} answers each member of its companies who writes to it, with the tools of its harness.'
    if not confirm:
        return (['This command changes nothing yet. With --confirm, the service gives the turns of the chats of '
                 f'{name} to the harness of {name}, which reads {data / "gateway/bridge.json"}.', who,
                 'To make the change, run:', command], report(bot, bool(bot.get('chat')), command + ' --json'))
    call(data, 'PATCH', f'/v1/team/bots/{bot["id"]}', {'chat': True})
    return [f'The chat of {name} is connected.', 'To check, run: coconuts status'], report(bot, True)


def disconnect(data: Path, argument: str) -> tuple[list[str], dict]:
    bot = find_bot(data, argument)
    # `plugin` is the mark of an earlier version, which held the agent and Coconuts until this command ran.
    call(data, 'PATCH', f'/v1/team/bots/{bot["id"]}', {'chat': False})
    call(data, 'PATCH', f'/v1/team/bots/{bot["id"]}', {'plugin': False})
    return [f'{bot["name"]} no longer answers in its chats.'], report(bot, False)


@contextlib.contextmanager
def home_lock(data: Path, home: str, name: str):
    """Hold the lock of one agent from the first read of the flags of its bot to the last write. A command for
    another agent does not wait. The lock is a file of the data folder with
    flock, so it holds across processes, and it goes with the process that holds it, also when that process dies."""
    folder = data / 'gateway'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / f'chat-{hashlib.sha256(os.path.realpath(home).encode()).hexdigest()[:16]}.lock'
    with open(path, 'a') as handle:
        deadline = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Stop(f'Another command for the agent {name} runs now, so this one changed nothing. Run it '
                               'again when the other one ends.') from None
                time.sleep(0.2)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=['connect', 'disconnect'])
    parser.add_argument('bot', metavar='agent')
    parser.add_argument('--confirm', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--data-dir', type=Path, default=host.DEFAULT_DATA, help=argparse.SUPPRESS)
    args = parser.parse_args(arguments)
    try:
        if not host.backend_module('service_base').team_folder(args.data_dir):
            raise Stop(FULL_MAC)
        if args.action == 'disconnect' and args.confirm:
            raise Stop('coconuts agent disconnect-chat takes no --confirm.')
        bot = find_bot(args.data_dir, args.bot)
        # The command reads the bot again under the lock, so it acts on the flags that the other command left.
        with home_lock(args.data_dir, bot['home'], bot['name']):
            lines, answer = connect(args.data_dir, args.bot, args.confirm) if args.action == 'connect' else disconnect(
                args.data_dir, args.bot)
    except Stop as stop:
        print(stop, file=sys.stderr)
        return 1
    print(json.dumps(answer, indent=2, sort_keys=True) if args.json else '\n'.join(lines))
    return 0


if __name__ == '__main__':
    sys.exit(main())
