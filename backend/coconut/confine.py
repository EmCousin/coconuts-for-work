"""`coconuts confine`: run one command of an agent run in a macOS sandbox, so that the run cannot directly read what
other members own (docs/install-and-update.md, "Confined runs of an agent of a company").

    coconuts confine [--member <member ID>] [--store <folder>]... [--own <path>]... [--read-only <path>]...
                    -- <command> [<argument>]...

The command builds a sandbox profile and replaces itself with `sandbox-exec` and the command, so the process ID stays
the same. The profile allows everything, then denies:

- reads and writes of Coconuts' whole data folder (the store, the logs, the folders of the members, the bridge). A
  confined run has no bridge,
- Apple Events and Launch Services (`open`), so the run cannot ask a program outside the sandbox to read for it,
- reads and writes of each `--store`: a folder of the harness that keeps the data of every member. Only a stat of the
  folder itself stays, because a harness makes it with mkdir(exist_ok=True). A store must be an existing folder, must
  not overlap the data folder in any spelling, and its path must not go through a symbolic link that root does not
  own. The path as given is kept too,
- writes of the whole install of Coconuts, of the Python that runs Coconuts with its site folders, and of each
  `--read-only` path. A symbolic link and the path that it names are both kept,
- writes of the folders above each denied path, so that a run cannot move such a folder away and read it at its new
  path.

It allows again:

- with `--member`, the private folder `<data>/members/<member ID>/` of that member, which it makes (mode 0700). An
  explicit `--read-only` path inside it stays read-only. A stat of the two folders above it is allowed too, because
  git resolves the real path. The command gets the path of the folder in COCONUT_MEMBER_FOLDER,
- each `--own` path inside a store. A path that ends with `/` is a folder. Another path is a prefix of the names of
  regular files in one folder: a folder whose name has the prefix stays closed. A symbolic link inside the store
  refuses the grant.

With `--member`, the sandbox runs HISTORY first, then the command with exec: the folder keeps its own git with no
remote, and one commit at the start of each run keeps what the earlier run changed. A run can write `.git/config` and
`.git/hooks` of that folder, so a git command on it outside the sandbox would run code of the run: Coconuts runs none.

The promise is no direct read: a run cannot read the private folder or the sessions of another member, or the data of
Coconuts. It is not a guard against a run that leaves code or text for a later process to use. The docs list these
limits. The data folder must have coconut.sqlite3, and no database file may be a symbolic link. A member ID must be
a member of an active space of this Mac. The tool closes each open descriptor above 2 before the run, and refuses a
readable descriptor 0, 1 or 2 on a file in the data folder or a store. A folder grant must not hold a store, and two
stores must not differ only in case. A path with a `..` part is refused. Each path goes to the profile as a parameter,
never as text of the profile. Each failure exits with 1 and runs nothing: the command never runs without the sandbox.
"""
from __future__ import annotations

from contextlib import closing, suppress
import fcntl
import os
from pathlib import Path
import re
import site
import sqlite3
import stat
import sys
import unicodedata

SANDBOX = '/usr/bin/sandbox-exec'
MEMBER = re.compile(r'[0-9a-f]{64}')
USAGE = ('Usage: coconuts confine [--member <member ID>] [--store <folder>]... [--own <path>]... '
         '[--read-only <path>]... -- <command> [<argument>]...')
# The characters that a regular expression of a profile reads as an operator.
SPECIAL = re.compile(r'([.\[\]()*+?{}|^$\\])')
# The history of the folder of the member ($1), inside the sandbox, then the command. A fault of git never stops the
# run: without git, or with the stub /usr/bin/git and no developer tools (it would ask to install them), it skips.
# The subshell clears each GIT_ variable and reads no user or system config, so no setting of the caller (a filter, a
# shared object folder) sends the files elsewhere; the command keeps its environment. No hook, no fsmonitor, no
# attributes or excludes file and no external diff runs, and no signing key is asked for. A `.git` that is not a real folder, or
# with a merge, a rebase, a cherry-pick or a revert in progress or unmerged files, gets no commit. bash -p, not sh:
# /bin/sh can be another shell, BASH_ENV and SHELLOPTS of the caller do not apply, and `exec --` keeps a command that
# starts with `-` a command. Only builtins clear the GIT_ variables.
HISTORY = r'''(
  unset $(compgen -v GIT_)
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
  g() { git -c core.hooksPath=/dev/null -c core.fsmonitor=false -c core.attributesFile=/dev/null \
    -c core.excludesFile=/dev/null "$@"; }
  command -v git && { [ "$(command -v git)" != /usr/bin/git ] || xcode-select -p; } && cd "$1" &&
  { [ -e .git ] || [ -L .git ] || g init -q; } && [ -d .git ] && [ ! -L .git ] && [ ! -e .git/MERGE_HEAD ] &&
  [ ! -e .git/CHERRY_PICK_HEAD ] && [ ! -e .git/REVERT_HEAD ] && [ ! -d .git/rebase-merge ] &&
  [ ! -d .git/rebase-apply ] && [ ! -e .git/sequencer ] && [ -z "$(g ls-files -u)" ] && g add -A &&
  { g diff --cached --quiet --no-ext-diff || g -c commit.gpgsign=false -c user.name=Coconuts \
    -c user.email=coconut@localhost commit -q --no-verify -m "$(date -u +%Y-%m-%dT%H:%M:%SZ)"; }
) </dev/null >/dev/null 2>&1
shift
exec -- "$@"
'''


class Refusal(Exception):
    pass


def members(root: Path) -> set[str]:
    """The member IDs of the active spaces of this Mac: the members of the log and the phone members. Read only."""
    found = set()
    try:
        with closing(sqlite3.connect((root / 'coconut.sqlite3').as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ('team_members', 'team_phones'):
                if table in tables and 'team_rooms' in tables:
                    found.update(row[0] for row in db.execute(f"SELECT t.member FROM {table} t JOIN team_rooms r "
                                                              "ON r.room=t.room WHERE r.state='active'"))
    except sqlite3.Error as error:
        raise Refusal(f'Coconuts could not read the members of this Mac: {error}.') from None
    return found


def given(value: str) -> Path:
    """The absolute path as the caller wrote it, with no symbolic link resolved."""
    if not value or '\0' in value or '\n' in value:
        raise Refusal(f'{value!r} is not a path.')
    # abspath removes `..` before the kernel resolves a link, so the rule and the run could name different folders.
    if '..' in Path(value).parts:
        raise Refusal(f'{value} has a .. part. Give the path without it.')
    return Path(os.path.abspath(os.path.expanduser(value)))


def real(value: str) -> Path:
    """The path as the kernel sees it (/tmp is /private/tmp), also when its end does not exist yet."""
    return Path(os.path.realpath(given(value)))


def inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def folded(path: Path) -> Path:
    """APFS and the sandbox ignore case and Unicode form, so a compare of two spellings of one folder must too."""
    return Path(unicodedata.normalize('NFD', str(path)).casefold())


def parse(argv: list[str]) -> tuple[dict, list[str]]:
    if '--' not in argv:
        raise Refusal(USAGE)
    split = argv.index('--')
    words, command = argv[:split], argv[split + 1:]
    options = {'--data-dir': [], '--member': [], '--store': [], '--own': [], '--read-only': []}
    for index in range(0, len(words), 2):
        if words[index] not in options or index + 1 == len(words):
            raise Refusal(f'{words[index]} is not an option of coconuts confine here. {USAGE}')
        options[words[index]].append(words[index + 1])
    if len(options['--data-dir']) != 1 or len(options['--member']) > 1 or not command:
        raise Refusal(USAGE)
    return options, command


def owned(value: str, stores: list[str]) -> Path:
    """The path of an --own grant under the real path of its store. A symbolic link below the store would let a grant
    name a path of another member, so it refuses the grant."""
    path = given(value)
    for store in stores:
        for base in (given(store), real(store)):
            if folded(path) != folded(base) and inside(folded(path), folded(base)):
                grant = real(store)
                for part in path.parts[len(base.parts):]:
                    grant /= part
                    if grant.is_symlink():
                        raise Refusal(f'--own {value} goes through the symbolic link {grant}.')
                return grant
    raise Refusal(f'--own {value} is not inside a --store.')


def python_paths() -> list[str]:
    """The Python that runs Coconuts and the folders that its start reads: a run that adds a .pth file there runs code
    outside the sandbox. Homebrew adds `<prefix>/lib/pythonX.Y/site-packages` beside the ones of `site`."""
    version = f'python{sys.version_info[0]}.{sys.version_info[1]}'
    return [sys.base_prefix, sys.prefix, sys.executable, *site.getsitepackages(), site.getusersitepackages(),
            os.path.join(os.path.dirname(os.path.dirname(sys.executable)), 'lib', version, 'site-packages')]


def profile(options: dict) -> tuple[str, dict[str, str]]:
    """The text of the profile and its parameters. The text names only parameters, so no value can change a rule."""
    root = real(options['--data-dir'][0])
    # A missing data folder means that the service keeps its data elsewhere, which this profile would leave open.
    if not (root / 'coconut.sqlite3').is_file():
        raise Refusal(f'{root} is not the data folder of Coconuts (it has no coconut.sqlite3), so the run is refused.')
    # The profile keeps only the data folder: a database file that links to another place stays readable there.
    for path in root.glob('coconut.sqlite3*'):
        if path.is_symlink():
            raise Refusal(f'{path} is a symbolic link, so the run could read its target. The run is refused.')
    rules = ['(version 1)', '(allow default)', '(deny appleevent-send)', '(deny lsopen)']
    params: dict[str, str] = {}
    denied: list[Path] = [root]

    def param(name: str, value) -> str:
        params[name] = str(value)
        return f'(param "{name}")'

    rules.append(f'(deny file-read* file-write* (subpath {param("DATA", root)}))')
    if options['--member']:
        member = options['--member'][0]
        if not MEMBER.fullmatch(member) or member not in members(root):
            raise Refusal('This member ID is not a member of an active company of this Mac. Run coconuts member or '
                          'coconuts company.')
        folder = root / 'members' / member
        for path in (folder.parent, folder):
            if path.is_symlink():
                raise Refusal(f'{path} is a symbolic link.')
            path.mkdir(mode=0o700, exist_ok=True)
            os.chmod(path, 0o700)
    cwd = folded(real(os.getcwd()))
    if inside(cwd, folded(root)) and not (options['--member'] and inside(cwd, folded(folder))):
        raise Refusal(f'The folder of the run, {os.getcwd()}, is inside the data folder of Coconuts, which the run '
                      'cannot read.')
    for number, value in enumerate(options['--store']):
        # A run could replace a symbolic link on the path, and the next call would then keep the wrong folder.
        # The links of the system belong to root, and a run cannot replace them.
        for path in (given(value), *given(value).parents):
            if path.is_symlink() and path.lstat().st_uid != 0:
                raise Refusal(f'--store {value} goes through the symbolic link {path}. Give the real path.')
        store = real(value)
        if not store.is_dir():
            raise Refusal(f'--store {value} is not an existing folder.')
        if inside(folded(store), folded(root)) or inside(folded(root), folded(store)):
            raise Refusal(f'--store {value} overlaps the data folder of Coconuts.')
        # On a volume that respects case, a grant could match the wrong one of two such stores.
        if folded(store) in map(folded, denied[1:]):
            raise Refusal(f'--store {value} differs from another --store only in case.')
        name = param(f'STORE{number}', store)
        rules += [f'(deny file-read* file-write* (subpath {name}))', f'(allow file-read-metadata (literal {name}))',
                  f'(deny file-write* (literal {param(f"STOREPATH{number}", given(value))}))']
        denied += [store, given(value)]
    # A readable standard descriptor on a denied file would read it without an open call that the sandbox checks.
    for fd in (0, 1, 2):
        try:  # a closed descriptor, a write-only one, a pipe or a socket reads no file
            if fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_WRONLY or not stat.S_ISREG(os.fstat(fd).st_mode):
                continue
        except OSError:
            continue
        try:
            path = Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b'\0')))
        except OSError:  # for example a path longer than MAXPATHLEN: the file could be anywhere
            raise Refusal(f'Descriptor {fd} reads a file whose path macOS cannot give, so the run is '
                          'refused.') from None
        if any(inside(folded(path), folded(folder)) for folder in denied):
            raise Refusal(f'Descriptor {fd} reads {path}, which the run must not read.')
    for number, value in enumerate(options['--own']):
        own = owned(value, options['--store'])
        if value.endswith('/'):
            if any(inside(folded(store), folded(own)) for store in denied[1:]):
                raise Refusal(f'--own {value} holds a --store, which the grant would open.')
            rules.append(f'(allow file-read* file-write* (subpath {param(f"OWN{number}", own)}))')
            continue
        pattern = param(f'OWN{number}', SPECIAL.sub(r'\\\1', str(own)))
        # Regular files only, with no / after the prefix: a folder whose name has the prefix stays closed, so a run
        # can neither list it nor move it out of the store.
        rules.append(f'(allow file-read* file-write* (require-all (regex (string-append "^" {pattern} "[^/]*$")) '
                     '(vnode-type REGULAR-FILE)))')

    def keep(prefix: str, values: list[str]) -> None:
        for number, path in enumerate(dict.fromkeys(p for value in values for p in (given(value), real(value)))):
            rules.append(f'(deny file-write* (subpath {param(f"{prefix}{number}", path)}))')
            denied.append(path)

    # The whole install of Coconuts (its source, its scripts) and its Python run outside the sandbox.
    keep('KEEP', [str(Path(__file__).resolve().parents[2]), *python_paths()])
    # The folder of the member is inside the install, so its grant comes after the install rule.
    if options['--member']:
        rules.append(f'(allow file-read* file-write* (subpath {param("MEMBER", folder)}))')
        # Only a stat of the two folders above it: git and `cd` resolve the real path of the folder.
        rules.append(f'(allow file-read-metadata (literal {param("DATAROOT", root)}) '
                     f'(literal {param("MEMBERS", folder.parent)}))')
    # An explicit --read-only path wins also inside the folder of the member.
    keep('READONLY', options['--read-only'])
    # A rename of a folder above a denied path would move the path out of its rule.
    above = dict.fromkeys(parent for path in denied for parent in path.parents)
    for number, path in enumerate(above):
        rules.append(f'(deny file-write* (literal {param(f"ABOVE{number}", path)}))')
    return '\n'.join(rules) + '\n', params


def main(argv: list[str]) -> int:
    try:
        if sys.platform != 'darwin':
            raise Refusal('coconuts confine works only on macOS, so it ran nothing.')
        options, command = parse(argv)
        text, params = profile(options)
        if not os.access(SANDBOX, os.X_OK):
            raise Refusal(f'This Mac has no {SANDBOX}, so coconuts confine ran nothing.')
        flags = [flag for name, value in params.items() for flag in ('-D', f'{name}={value}')]
        env = dict(os.environ)
        if 'MEMBER' in params:
            env['COCONUT_MEMBER_FOLDER'] = params['MEMBER']
            command = ['/bin/bash', '-p', '-c', HISTORY, 'coconut-confine', params['MEMBER'], *command]
        # A descriptor that the caller left open would read a file without an open call that the sandbox checks.
        for fd in [int(name) for name in os.listdir('/dev/fd') if int(name) > 2]:
            with suppress(OSError):  # the descriptor of the listing itself is closed already
                os.close(fd)
        # exec keeps the process ID. sandbox-exec refuses a profile that it cannot read, and then runs nothing.
        os.execve(SANDBOX, [SANDBOX, *flags, '-p', text, '--', *command], env)
    except Refusal as refusal:
        print(f'coconuts confine: {refusal}', file=sys.stderr)
    except OSError as error:
        print(f'coconuts confine: {error.strerror or error}. It ran nothing.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
