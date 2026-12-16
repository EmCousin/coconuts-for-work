"""mote behind the interface of the runner (base.Harness): the harness that Coconuts brings with it.

mote (https://github.com/slavingia/mote) is a small agent: one loop, four tools and a home of plain files. Coconuts has a
copy of it in `vendor/mote/` of its install folder (scripts/vendor_mote.py), so a Mac needs no install of mote. A run is
`<python> -c "from mote.cli import main; main()" --json [--session <id>]` with that copy on PYTHONPATH and the agent
folder as MOTE_HOME: mote makes its own files there at the first run (SOUL.md, BODY.md, config.json).

The key of the model comes from one of two files of KEY=value lines (key_place). An agent folder that is a mote home
already can have its own `.env` with one of KEYS: then that file gives the key. Else the key is in
`<data>/mote/mote.env` (mode 0600), the place for a new Mac. Of the file, the mote process gets only the variables
that sign it in or name the address of its model (passed): a file can hold more, and a variable such as PYTHONHOME or
HOME must not change how mote starts. The runner copies no key from one file to the other. mote masks each value of
a `.env` of the home in what the model reads, and gives the shell of the agent each variable of the `.env` of the
home, as mote does without this runner. The shell of the agent can read the files of this Mac account.

A home that is a mote home already stays as it is: mote makes its files only in a folder without config.json. mote
runs no turn for a home whose config.json names no owner, and asks for one only at a terminal. So a new home gets the
name of the account of this Mac as its owner (MOTE_OWNER), and so does the config.json of a mote home that names none
(fill_owner). A config.json that is not mote's, in a folder that is no mote home, is the file of another program: the
runner leaves it, and the agent says that its folder holds the file of another program (prepare, NOT_A_HOME). A home with `.git` in it gets one commit of mote for each turn: that is what
mote does for each home under git (`mote git`), with or without this runner.

The agent calls `mote recall` and `mote state` in its shell, so `<data>/mote/bin/mote` starts the same copy (shim).
"""
from __future__ import annotations

import json
import os
import shlex
import stat
import tempfile
import sys
from pathlib import Path

from .base import Harness, base_env, env_file

# The copy of mote: the package `mote` is the folder vendor/mote of the install folder.
VENDOR = Path(__file__).resolve().parents[3] / 'vendor'
START = 'from mote.cli import main; main()'
# The variables that sign mote in to a model provider (mote/secrets.py, PROVIDER).
KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'OPENAI_API_KEY', 'MOTE_KEY')
# The start of a key that set_key stores as KEYS[0] without a name.
BARE = 'sk-ant-'
# The other variables that mote's providers read (mote/providers): the address of the model, and the file of the
# Google account for a model on Vertex. With KEYS and the key that a config.json names, this is each variable that a
# provider of mote reads, and the mote process gets no other one of a key file.
ADDRESSES = ('ANTHROPIC_BASE_URL', 'ANTHROPIC_VERTEX_BASE_URL', 'OPENAI_BASE_URL', 'GOOGLE_APPLICATION_CREDENTIALS')
# Names of mote's own config.json (mote/home.py, DEFAULTS). A config.json with one of them is mote's.
MOTE_CONFIG = ('learn_after', 'compact_at', 'keep_recent', 'body_in_prompt', 'output_cap', 'background_after')
# The counters of mote's usage, with the names of usage.TOKEN_FIELDS.
TOKENS = {'in': 'input_tokens', 'out': 'output_tokens', 'read': 'cache_read_tokens', 'write': 'cache_write_tokens'}


def owner() -> str:
    """The owner of a home that names none: the full name of the account of this Mac, else its login name."""
    import pwd
    try:
        account = pwd.getpwuid(os.getuid())
    except KeyError:
        return os.environ.get('USER') or 'the person who runs this Mac'
    return account.pw_gecos.split(',')[0].strip() or account.pw_name


def read_config(home: Path) -> dict | None:
    """The config.json of a home as an object, or None: no file, a link, or no JSON object."""
    path = home / 'config.json'
    if path.is_symlink() or not path.is_file():
        return None
    try:
        config = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return config if isinstance(config, dict) else None


def mote_home(home: Path, config: dict) -> bool:
    """Whether the folder is clearly a home of mote: it has SOUL.md, or its config.json has names of mote's own."""
    return (home / 'SOUL.md').is_file() or any(name in config for name in MOTE_CONFIG)


def fill_owner(home: Path) -> bool:
    """Name the owner in the config.json of a mote home that names none. Return False for a config.json without an
    owner that is not clearly mote's: it stays as it is, and mote cannot run there. mote reads the owner from that file
    only."""
    config = read_config(home)
    if config is None or str(config.get('owner') or '').strip():
        # No config.json: mote makes the home, with MOTE_OWNER. A file that is no object: mote reports it.
        return True
    if not mote_home(home, config):
        return False
    config['owner'] = owner()
    with tempfile.NamedTemporaryFile('w', dir=home, prefix='.config-', suffix='.json', delete=False) as handle:
        handle.write(json.dumps(config, indent=2) + '\n')
    # The file keeps its mode: a temporary file is 0600.
    os.chmod(handle.name, stat.S_IMODE(os.stat(home / 'config.json').st_mode))
    os.replace(handle.name, home / 'config.json')
    return True


class Mote(Harness):
    name = 'mote'
    label = 'mote'
    sign_in = 'Put the key of the model in {file}, as one line ANTHROPIC_API_KEY=... The file has mode 0600.'
    MISSING = 'Coconuts on this Mac has no copy of mote. Update Coconuts on the Mac.'
    SIGNED_OUT = ('I cannot answer yet: mote needs a model API key. See the Linux setup guide for model access.'
                  if sys.platform == 'linux' else
                  'I cannot answer yet: Coconuts on this Mac is not set up. Open Coconuts on the Mac to finish the set-up.')
    persona = 'SOUL.md'
    takes_key = True
    key_note = ' An agent folder that has a key in its own `.env` keeps that key: mote reads it first.'
    # An agent folder with a config.json of another program (fill_owner).
    NOT_A_HOME = ('I cannot answer yet: the folder of this agent holds a `config.json` of another program, so Coconuts '
                  'did not write there. Choose another folder for the agent.')

    @property
    def key_file(self) -> Path:
        return self.data / 'mote' / 'mote.env'

    def binary(self) -> str | None:
        return str(VENDOR / 'mote') if (VENDOR / 'mote' / 'cli.py').is_file() else None

    def version(self) -> str | None:
        try:
            return (VENDOR / 'mote' / 'VERSION').read_text().split()[0]
        except (OSError, IndexError):
            return None

    def key_place(self, home: Path | None) -> tuple[str | None, dict]:
        """Where the key of a home is, and the variables of that file: 'home' for the `.env` of the agent folder,
        'data' for the key file of the data folder, or None."""
        config = (read_config(home) if home else None) or {}
        # The keys of mote, and each variable that the config.json of the home names as the key of a model.
        named = [config.get('key'), *(model.get('key') for model in (config.get('models') or {}).values()
                                      if isinstance(model, dict))] if isinstance(config.get('models') or {}, dict) else []
        keys = (*KEYS, *(name for name in named if isinstance(name, str) and name))
        places = ([('home', home / '.env', False)] if home else []) + [('data', self.key_file, True)]
        for place, path, private in places:
            found = env_file(path, private)
            if any(found.get(name) for name in keys):
                return place, {name: found[name] for name in (*keys, *ADDRESSES) if found.get(name)}
        return None, {}

    def account(self, home: Path | None = None) -> dict:
        place = self.key_place(home)[0]
        # `key` says only whether a file has a key, and `key_in` which file. Never the value.
        return {'signed_in': place is not None, 'account': None, 'key': place is not None, 'key_in': place,
                'version': self.version(), 'sign_in': self.sign_in.format(file=self.key_file)}

    def has_key(self, home: Path | None = None) -> bool | None:
        return self.key_place(home)[0] is not None

    def _write_key_file(self, lines: list[str]) -> None:
        """Write the key file with mode 0600 from its first byte, in one step."""
        self.key_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        new = self.key_file.with_name('mote.env.new')
        new.unlink(missing_ok=True)
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as file:
            file.write(''.join(line + '\n' for line in lines))
        os.replace(new, self.key_file)

    def _other_lines(self) -> list[str]:
        """The lines of the key file that hold no key, for example the address of a server."""
        try:
            lines = self.key_file.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            return []
        return [line for line in lines
                if line.strip() and line.strip().removeprefix('export ').partition('=')[0].strip() not in KEYS]

    def set_key(self, text: str) -> None:
        text = text.strip()
        name, mark, value = text.partition('=')
        name = name.strip().removeprefix('export ').strip()
        if not mark or name not in KEYS:
            # A key alone gets a name only when its shape says the provider: `sk-ant-` is a key of the provider that
            # a new mote home uses (mote/home.py, DEFAULTS). Each other key comes with its name.
            if not text.startswith(BARE):
                raise ValueError(f'Coconuts does not know this key by its shape. A key alone starts with {BARE}. For '
                                 'another key give one line NAME=key, with one of these names: ' + ', '.join(KEYS)
                                 + '. Nothing changed.')
            name, value = KEYS[0], text
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        # No error names the value. A key is one word: no space, no line break, and no address of a server.
        if (not 20 <= len(value) <= 500 or not value.isascii() or not value.isprintable() or '://' in value
                or any(letter.isspace() for letter in value)):
            raise ValueError('This is not a key of a model: a key is one word of 20 to 500 characters. Nothing changed.')
        self._write_key_file(self._other_lines() + [f'{name}={value}'])

    def remove_key(self) -> bool:
        had = any(env_file(self.key_file).get(name) for name in KEYS)
        if had:
            rest = self._other_lines()
            if rest:
                self._write_key_file(rest)
            else:
                self.key_file.unlink(missing_ok=True)
        return had

    def session_lost(self, home: Path, session: str) -> bool:
        # mote ends without a word for a session that it does not have, so its module looks first.
        return not (home / 'sessions' / f'{session}.jsonl').is_file()

    def prepare(self, home: Path) -> str | None:
        if not fill_owner(home):
            return self.NOT_A_HOME
        # The command `mote` for the shell of the agent.
        text = (f'#!/bin/sh\nPYTHONDONTWRITEBYTECODE=1 PYTHONPATH={shlex.quote(str(VENDOR))} exec {shlex.quote(sys.executable)} -c '
                f'{shlex.quote(START)} "$@"\n')
        shim = self.data / 'mote' / 'bin' / 'mote'
        try:
            if not shim.is_file() or shim.read_text() != text:
                shim.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                shim.write_text(text)
                shim.chmod(0o700)
        except OSError:
            pass

    def command_line(self, home: Path, session: str | None) -> tuple[list[str], dict]:
        env = base_env()
        env.update(self.key_place(home)[1])
        env.update(PYTHONPATH=str(VENDOR), MOTE_HOME=str(home), MOTE_OWNER=owner(), PYTHONDONTWRITEBYTECODE='1',
                   PATH=os.pathsep.join(filter(None, (str(self.data / 'mote' / 'bin'), env.get('PATH')))))
        return [sys.executable, '-c', START, '--json'] + (['--session', session] if session else []), env

    def prompt(self, text: str) -> dict:
        return {'type': 'prompt', 'text': text}

    def stop(self) -> dict:
        return {'type': 'stop'}

    def events(self, line: str, run: dict):
        """The events of one line of `mote --json`: the session, a note, or a patch of the state of the turn. The idle
        state ends the turn, and its stop reason gives the outcome."""
        try:
            event = json.loads(line)
        except ValueError:
            return
        if not isinstance(event, dict):
            return
        kind = event.get('type')
        if kind == 'session' and isinstance(event.get('id'), str):
            yield 'session', event['id']
            if isinstance(event.get('model'), str):
                yield 'usage', {'model': event['model']}
        elif kind == 'text' and isinstance(event.get('text'), str):
            yield 'text', event['text']
        elif kind in ('note', 'error') and str(event.get('text') or event.get('message') or '').strip():
            yield 'note', ' '.join(str(event.get('text') or event.get('message')).split())
        if kind != 'state' or not isinstance(event.get('patch'), dict):
            return
        patch = event['patch']
        said = run.setdefault('said', set())
        messages = [(key, message) for key, message in (patch.get('messages') or {}).items()
                    if isinstance(message, dict) and key not in said and str(message.get('text') or '').strip()]
        for key, message in sorted(messages, key=lambda item: item[1].get('at') or 0):
            said.add(key)
            yield 'send', key, str(message['text'])
        if isinstance(patch.get('model'), str):
            yield 'usage', {'model': patch['model']}
        if isinstance(patch.get('usage'), dict):
            # The state has what this process used, and a process runs one turn. A patch holds only the counters that
            # changed, and the first patch of a process holds those of the turn before: the runner keeps the newest
            # value of each, so at the idle state it has the usage of this turn.
            yield 'usage', {TOKENS[name]: int(count or 0) for name, count in patch['usage'].items() if name in TOKENS}
        if patch.get('state') == 'idle':
            stop = patch.get('stop')
            if stop == 'end_turn' or (said and stop in ('max_tokens', 'refusal')):
                yield 'end', 'success'
            else:
                yield 'end', 'cancelled' if stop == 'cancelled' else 'failed'


HARNESS = Mote
