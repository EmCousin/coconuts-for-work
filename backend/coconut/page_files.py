"""Pages as files: the Library pages of each agent in its own folder, on a Mac where the person turned it on.

Each page is one folder `<agent folder>/pages/<key>/` with two files:

    page.json   id, title, format, summary, version, created_at, updated_at, task_id, and expires_at, pinned and
                audience when the page has them. The folder names the key, and the folder of the agent names the agent.
    page.md     the current content, exactly as saved: Markdown, or the body of an HTML page in page.html.

Coconuts also writes index.html, the page for a browser (page_index.py). It is derived: Coconuts never reads it, it is
not a version, and the stamp ignores it. A save, an adopted edit and `--move` write it, a read writes it again when it is
missing or older than the kit, and `--back` and a delete remove it.

The folder of the pages of an agent is `bot['folder']`, the folder of the space that owns the agent, which a person sets
(`PATCH /v1/team/bots/<bot>`, or `--folder` of the move) and Coconuts never derives. One folder has one agent. An agent
without it keeps its pages under its home, where an older Coconuts put them. A folder changes only after a read of the
current one finds no page. A removed agent keeps its files, which nothing reads; the sync deletes their entries. There
are no old versions: nothing read them. A save writes the content file first, then page.json, each whole
(write_file). Coconuts finds a page by its ID with a read of each `pages/*/page.json`, cached by the change time
and the size of the file.

One switch for each Mac: the settings row `pages_in_files`. Without it, Coconuts keeps pages in the rows `documents` and
`document_versions` as before (documents.RowPages). With it, the files are the one copy of each page (FilePages), and
the rows stay as they were at the move. Documents._pages chooses the store. Nothing that goes to another Mac changes:
the page entries of a space, the page IDs and the routes of the apps are the same with both stores.

page.json also holds `stamp`, the size and the change time of the content file at the last write. An agent can edit
page.md itself: a direct edit becomes a new version when Coconuts next reads the page (_page), so the Library, the apps
and the copy of a space show it.

The person moves the pages once, with Coconuts stopped: `python3 -m coconut.page_files --data-dir <dir>` lists what
`--move` does and each problem, and changes nothing. `--move` writes the files of the current version of each page and
then turns the switch on. On a team-only Mac, `--folder <agent>=<path>` gives an agent its space folder in the same
transaction. `--back` takes no `--folder`: it writes the files back into the rows as the current version of each page,
and turns the switch off. The files stay. The command also reads the data folder of an old full install, whose pages go
to the agent folder of each agent (profiles.home).

Known limits: a file write is not part of the SQLite transaction of a save, so a save that fails after its write keeps
the new files without its event. Two page.json files with one ID show once. A key folder that is a link, or a name that
only differs in case from the key, makes a save fail with the reason. A direct edit between the read of the fields and
the read of the content can send the new content under the earlier version once; the next read adopts the edit and
sends the next version. A page path is checked before it is opened: an agent that swaps a parent folder in between is
not defended against, because the agent already reads and writes these files as the same user.

The old path: RowPages on a team-only Mac, and the pages under `bot['home']` there. After every Mac has moved, delete:
RowPages and the choice in Documents._pages (documents.py), the switch, `--move` and `--back` (this module), the
tables `documents` and `document_versions` with documents.SCHEMA.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import sqlite3
from stat import S_ISLNK, S_ISREG
import sys
import tempfile
import threading

SETTING = 'pages_in_files'
PAGES = 'pages'
META = 'page.json'
CONTENT = {'markdown': 'page.md', 'html': 'page.html'}
# The page for a browser, which Coconuts writes and never reads (page_index.py).
INDEX = 'index.html'
# The fields that the place of a page gives, so page.json does not hold them.
PLACE = ('bot_id', 'key', 'size')

_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()


class PageError(ValueError):
    pass


def write_file(path: Path, text: str) -> None:
    """Write a file whole, so a reader never sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, prefix='.' + path.name + '-',
                                     delete=False) as handle:
        handle.write(text)
    os.replace(handle.name, path)


def enabled(db) -> bool:
    """True when this Mac keeps its pages as files. A store without the settings table (a team-only Mac) keeps rows."""
    try:
        row = db.execute('SELECT value FROM settings WHERE key=?', (SETTING,)).fetchone()
    except sqlite3.OperationalError:
        return False
    return bool(row) and json.loads(row[0]) is True


def _check(path: Path, home: Path) -> None:
    """Refuse a path with a link in it, or outside the agent folder (profiles._safe raises ProfileError)."""
    from .profiles import ProfileError, _safe
    try:
        _safe(Path(path), Path(home))
    except ProfileError as error:
        raise PageError(f'{path}: {error}') from None


def _fields(path: Path) -> dict:
    """The fields of one page.json, cached by its change time and size."""
    from .documents import FORMATS
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    with _CACHE_LOCK:
        hit = _CACHE.get(path)
    if hit is None or hit[0] != stamp:
        fields = json.loads(path.read_bytes())
        if not (isinstance(fields, dict) and isinstance(fields.get('id'), str) and isinstance(fields.get('title'), str)
                and fields.get('format') in FORMATS and type(fields.get('version')) is int):
            raise PageError(f'{path} needs id, title, format and version.')
        hit = (stamp, fields)
        with _CACHE_LOCK:
            _CACHE[path] = hit
    return dict(hit[1])


def _lstat(path: Path) -> tuple[int, int, int]:
    """The mode, the size and the change time of a path itself, not of a link's target, or zeros when it is missing.
    Another error, for example a refused permission, raises."""
    try:
        found = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return 0, 0, 0
    return found.st_mode, found.st_size, found.st_mtime_ns


def _write_meta(folder: Path, fields: dict, stamp) -> None:
    """Write page.json with the size and the change time of the content file (`stamp`), as one save left them."""
    fields = {name: value for name, value in fields.items() if name not in PLACE}
    write_file(folder / META, json.dumps(dict(fields, stamp=stamp), indent=2, sort_keys=True) + '\n')


def _write_index(folder: Path, fields: dict, index) -> None:
    """Write index.html of a page folder (page_index.py), when `index` is given: the photo reader of the service, or of
    the command (_photos). A missing kit leaves the file as it was: it is not the page."""
    from .page_index import page
    if index is None:
        return
    content = read(folder.parent.parent, folder.name, fields['format'])
    try:
        if content is not None:
            _check(folder / INDEX, folder.parent.parent)
            write_file(folder / INDEX, page(fields, content, index))
    except (OSError, ValueError) as error:
        logging.getLogger(__name__).warning('Coconuts did not write %s: %s', folder / INDEX, error)


def _stale_index(folder: Path, content_time: int) -> bool:
    """True when index.html is missing, or older than the kit of the apps (page_index.KIT), the content file or
    page.json: an earlier write of it failed."""
    from .page_index import kit_time
    try:
        return _lstat(folder / INDEX)[2] < max(kit_time(), content_time, _lstat(folder / META)[2])
    except OSError:
        return False


def _page(folder: Path, adopt: bool = True, index=None) -> tuple[dict | None, str | None]:
    """The page of one key folder as a page without its agent, or the problem that keeps Coconuts from reading it.
    (None, None) for a folder without page.json. `adopt` writes the new version of a direct edit into page.json; the
    command (run) only reads. With `adopt` and `index`, an edit or a missing or older index.html writes index.html."""
    from .documents import KEY, MAX_CONTENT
    path = folder / META
    try:
        meta = _lstat(path)[0]
        if S_ISLNK(_lstat(folder)[0]) or S_ISLNK(meta):
            return None, f'{folder} has a link. Coconuts does not read it.'
        if not meta:
            return None, None
        if not S_ISREG(meta):
            return None, f'{path} is not a regular file.'
        if not KEY.fullmatch(folder.name):
            return None, f'{folder}: the name is not a key (lowercase letters, digits and hyphens).'
        fields = _fields(path)
        body = _lstat(folder / CONTENT[fields['format']])
        if body[0] and not S_ISREG(body[0]) or body[1] > MAX_CONTENT:
            raise PageError(f'its content file is not a regular file of at most {MAX_CONTENT} bytes.')
        if fields.pop('stamp', None) != list(body[1:]) and body[0]:
            # A direct edit of the content file is a new version, when Coconuts next reads the page.
            fields.update(version=fields['version'] + 1, updated_at=datetime.fromtimestamp(
                body[2] / 1e9, timezone.utc).isoformat().replace('+00:00', 'Z'))
            if adopt:
                _write_meta(folder, fields, list(body[1:]))
                _write_index(folder, fields, index)
        elif adopt and index is not None and _stale_index(folder, body[2]):
            _write_index(folder, fields, index)
    except (OSError, ValueError) as error:
        return None, f'Coconuts cannot read {path}: {error}'
    return dict(sorted(dict(fields, key=folder.name, size=body[1]).items())), None


def scan(home, adopt: bool = True, index=None) -> tuple[list[dict], list[str]]:
    """The pages of an agent folder, each as a page without its agent, and the problems of the pages that Coconuts
    cannot read. A folder with a link on its way is not read."""
    home = Path(home)
    base = home / PAGES
    try:
        _check(base, home)
        folders = sorted(base.iterdir()) if base.is_dir() else []
    except (OSError, PageError) as error:
        return [], [f'Coconuts cannot read {base}: {error}']
    found = [_page(folder, adopt, index) for folder in folders]
    return [page for page, _ in found if page], [problem for _, problem in found if problem]


def find(home, key: str, adopt: bool = True, index=None) -> dict | None:
    """The page of one key in an agent folder, as scan lists it, or None. It reads only the folder of the key. The
    folder must have the key as its exact name, also on a file system that ignores case."""
    from .documents import KEY
    base = Path(home) / PAGES
    try:
        if not KEY.fullmatch(key) or key not in os.listdir(base):
            return None
        _check(base / key, Path(home))
    except (OSError, PageError):
        return None
    page, problem = _page(base / key, adopt, index)
    if page is None and problem and S_ISREG(_lstat(base / key / META)[0]):
        # A page whose content file cannot be read keeps its ID for the next save, so its space shares stay.
        try:
            fields = _fields(base / key / META)
        except (OSError, ValueError):
            return None
        page = dict(sorted(dict(fields, key=key, size=0).items()))
        page.pop('stamp', None)
    return page


def read(home, key: str, page_format: str, strict: bool = False) -> str | None:
    """The content of a page as saved, or None when its file is missing or is a link. The service shows bytes that are
    not UTF-8 as replacement characters; `strict` (--back) gives None for them."""
    from .documents import MAX_CONTENT
    path = Path(home) / PAGES / key / CONTENT[page_format]
    try:
        _check(path, home)
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
            found = os.fstat(handle.fileno())
            if not S_ISREG(found.st_mode) or found.st_size > MAX_CONTENT:
                return None
            return handle.read().decode('utf-8', errors='strict' if strict else 'replace')
    except (OSError, ValueError):
        return None


def _place(home: Path, key: str) -> Path:
    """The folder of a key, for a write. A link on the way, or another folder with the name of the key in other
    letters, raises PageError."""
    folder = home / PAGES / key
    for path in (folder, folder / META, *(folder / name for name in CONTENT.values())):
        _check(path, home)
    try:
        clashes = [path.name for path in (home / PAGES).iterdir() if path.name != key and path.name.lower() == key]
    except FileNotFoundError:
        clashes = []
    if clashes:
        raise PageError(f'The folder {home / PAGES / clashes[0]} has the name of the key {key} in other letters. '
                        'Rename it or remove it.')
    return folder


def write(home, page: dict, content: str | None = None, index=None) -> None:
    """Write a page: its content first, when it is given, then page.json, then index.html with `index`. A key folder
    with the same name in other letters, or a link on the way, raises PageError."""
    from .documents import MAX_CONTENT
    folder = _place(Path(home), page['key'])
    path = folder / CONTENT[page['format']]
    earlier = _lstat(path)
    old = path.read_bytes() if content is not None and S_ISREG(earlier[0]) and earlier[1] <= MAX_CONTENT else None
    if content is not None:
        write_file(path, content)
    stamp = list(_lstat(path)[1:]) if content is not None else _fields(folder / META).get('stamp')
    try:
        _write_meta(folder, page, stamp)
    except OSError:
        # The content file and page.json stay a pair: the earlier content comes back, with its change time.
        if old is not None:
            path.write_bytes(old)
            os.utime(path, ns=(earlier[2], earlier[2]))
        elif content is not None:
            path.unlink(missing_ok=True)
        raise
    if content is not None:
        for name in CONTENT.values():
            if name != CONTENT[page['format']]:
                (folder / name).unlink(missing_ok=True)
    _write_index(folder, page, index)


def remove(home, key: str, index: bool = True) -> None:
    """Remove a page: its content first, then page.json. A path that is a link or not a file raises PageError before
    anything goes. Other files of the folder stay."""
    home = Path(home)
    folder = home / PAGES / key
    with _CACHE_LOCK:
        _CACHE.pop(folder / META, None)
    paths = [folder / name for name in (*CONTENT.values(), META, *[INDEX][:index])]
    for path in paths:
        _check(path, home)
        if _lstat(path)[0] and not S_ISREG(_lstat(path)[0]):
            raise PageError(f'{path} is not a file.')
    for path in paths:
        path.unlink(missing_ok=True)
    try:
        folder.rmdir()
    except OSError:
        pass


class FilePages:
    """The pages of a Mac with `pages_in_files` on. It has the methods of documents.RowPages. The caller holds the
    service lock for a write."""

    def __init__(self, service):
        self.service = service

    def home(self, bot: dict) -> Path | None:
        """The folder of the pages of an agent: its space folder, else its home, or None. A chat keeps its pages in the
        folder of its agent."""
        from .service_base import ServiceError
        try:
            if bot.get('chat_of'):
                bot = self.service._get('bots', bot['chat_of'])
            return Path(bot.get('folder') or bot['home'])
        except (ServiceError, ValueError, KeyError):
            return None

    def _missing(self, home: Path) -> bool:
        """True for a space folder that is gone: a read failure, so the sync keeps its entries and a save waits."""
        return not home.is_dir()

    def _adopt(self) -> bool:
        """Write the version of a direct edit only under the lock of saves and deletes. A read without the lock computes
        the same version without the write, and the next read under the lock writes it."""
        return self.service.lock._is_owned()

    def _index(self, agent: str):
        """The photo reader for index.html (page_index.page). Always None: the service writes no index.html."""
        return None

    def _agents(self) -> list[tuple[str, Path]]:
        """Each agent that the Library shows, with its folder. One folder has one agent: the first one."""
        return list(_owners({agent['id']: agent for agent in self.service._all('bots')}, self.home).values())

    def _folder(self, bot_id: str) -> tuple[str, Path | None]:
        """The ID and the folder of the owner of the pages of `bot_id`, an agent or a chat (it follows `chat_of`). A deleted agent still has its folder, so its pages can go."""
        from .service_base import ServiceError
        try:
            bot = self.service._get('bots', bot_id)
        except ServiceError:
            return bot_id, None
        agent, home = bot.get('chat_of') or bot_id, self.home(bot)
        # One folder has one agent (_agents). A further agent of the folder, as Coconuts on the agent folder, reads and
        # saves the pages of that agent, as a chat does. A deleted agent keeps a folder that no live agent has.
        owner = dict((_identity(folder), found) for found, folder in self._agents()).get(_identity(home)) if home else None
        if bot.get('_deleted') and owner not in (None, agent):
            return agent, None
        return owner or agent, home

    def all(self) -> list[dict]:
        """Every page. `failed` keeps the agents with a page that Coconuts cannot read, so the space sync keeps the
        entries of their pages (TeamPages._team_steps)."""
        documents, ids, self.failed = [], set(), set()
        for bot_id, home in self._agents():
            pages, problems = scan(home, self._adopt(), self._index(bot_id))
            if problems or self._missing(home):
                self.failed.add(bot_id)
            for page in pages:
                if page['id'] not in ids:
                    ids.add(page['id'])
                    documents.append(dict(sorted(dict(page, bot_id=bot_id).items())))
        return documents

    def get(self, page_id) -> dict | None:
        for bot_id, home in self._agents():
            for page in scan(home, self._adopt(), self._index(bot_id))[0]:
                if page['id'] == page_id:
                    return dict(sorted(dict(page, bot_id=bot_id).items()))
        return None

    def of_bot(self, bot_id: str, reader: bool = False) -> list[dict]:
        """The pages of an agent. A chat has none: its pages are those of its agent. A `reader`, as the tool read of
        a further agent of the folder, gets the pages of the folder's agent, as of_key does."""
        agent, home = self._folder(bot_id)
        if home is None or agent != bot_id and not reader:
            return []
        pages, problems = scan(home, self._adopt(), self._index(agent))
        self.failed = {agent} if problems or self._missing(home) else set()
        return [dict(sorted(dict(page, bot_id=agent).items())) for page in pages]

    def of_key(self, bot_id: str, key: str) -> dict | None:
        agent, home = self._folder(bot_id)
        page = find(home, key, self._adopt(), self._index(agent)) if home is not None else None
        return dict(sorted(dict(page, bot_id=agent).items())) if page else None

    def content(self, page: dict) -> str | None:
        """The content of the current version of a page, or None when the page now has another version."""
        agent, home = self._folder(page['bot_id'])
        current = find(home, page['key'], self._adopt(), self._index(agent)) if home is not None else None
        if current is None or current['id'] != page['id'] or current['version'] != page['version']:
            return None
        return read(home, page['key'], current['format'])

    def _write(self, page: dict, content: str | None) -> None:
        from .service_base import ServiceError
        agent, home = self._folder(page['bot_id'])
        if home is None or self._missing(home):
            raise ServiceError(409, 'The agent has no folder for its pages. Restore its agent folder.')
        if page['version'] == 1 and _lstat(home / PAGES / page['key'])[0]:
            raise ServiceError(409, f'{home / PAGES / page["key"]} holds files that are not a page. Choose another '
                                    'key.')
        try:
            write(home, page, content, self._index(agent))
        except (OSError, PageError) as error:
            raise ServiceError(409, f'Coconuts did not save the page. {error}') from None

    def put(self, page: dict) -> None:
        """Write the fields of a page, for example its pin."""
        self._write(page, None)

    def save(self, page: dict, content: str) -> None:
        self._write(page, content)

    def remove(self, page: dict) -> None:
        home = self._folder(page['bot_id'])[1]
        from .service_base import ServiceError
        if home is not None:
            try:
                remove(home, page['key'], False)
            except PageError as error:
                raise ServiceError(409, f'Coconuts did not delete the page. {error}') from None


# The move of the pages, once, by the person (main).

def _homes(root: Path, db) -> tuple[dict, callable, bool]:
    """The agents of the store, the folder of an agent, and whether the store is of a team-only Mac."""
    from .profiles import AgentProfiles
    from .service_base import TEAM_MODE, folder_mode
    team = folder_mode(db) == TEAM_MODE
    agents = {identity: json.loads(data) for identity, data in db.execute('SELECT id, data FROM bots ORDER BY rowid')}
    profiles = AgentProfiles(root)

    def home(agent: dict) -> Path | None:
        try:
            return Path(agent.get('folder') or agent['home']) if team else profiles.home(agent)
        except (ValueError, KeyError):
            return None
    return agents, home, team


def taken(bots, bot_id: str, folder) -> bool:
    """True when another agent of a team-only Mac has the folder as its folder or its home, however it is spelled."""
    return any(_identity(agent.get('folder') or agent['home']) == _identity(folder) for agent in bots if agent['id'] != bot_id)


def _identity(folder) -> tuple | str:
    """One folder however it is spelled, also on a file system that ignores case."""
    try:
        found = os.stat(folder)
    except OSError:
        return os.path.realpath(folder)
    return found.st_dev, found.st_ino


def _owners(agents: dict, home) -> dict:
    """The agent of each folder, as the service finds it (FilePages._agents): {real path: (agent ID, folder)}."""
    owners = {}
    for agent in agents.values():
        if not agent.get('_deleted') and not agent.get('chat_of'):
            folder = home(agent)
            if folder is not None:
                owners.setdefault(_identity(folder), (agent['id'], folder))
    return owners


def _move(db, agents: dict, home, write_files: bool, team: bool = False) -> list[str]:
    """`--move` and its dry run: the plan of each page, and each problem with the word PROBLEM."""
    owners = _owners(agents, home)
    shared = {row[0] for row in db.execute('SELECT document FROM team_page_shares')} if db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='team_page_shares'").fetchone() else set()
    lines, plans, targets = [], [], {}
    rows = [json.loads(data) for (data,) in db.execute('SELECT data FROM documents ORDER BY rowid')]
    if not team and any('audience' in document for document in rows):
        return ['  PROBLEM Some pages still have the team shares of an older Coconuts. Start Coconuts once, quit it, '
                'then run this again.']
    known = {document['id']: (agents.get(document['bot_id']) or {}).get('chat_of') or document['bot_id']
             for document in rows}
    for agent, folder in owners.values():
        found, problems = scan(folder, False)
        lines += [f'  PROBLEM {problem}' for problem in problems]
        lines += [f'  PROBLEM {folder / PAGES / page["key"]}: a page that Coconuts no longer has, or a page of another '
                  'agent, for example one deleted after --back. Remove the folder.' for page in found
                  if known.get(page['id']) != agent]
    for document in rows:
        bot = agents.get(document['bot_id'])
        agent = agents.get(bot.get('chat_of')) if bot and bot.get('chat_of') else bot
        name = f'{document["key"]} ({document["id"]})'
        folder = home(agent) if agent and not agent.get('_deleted') else None
        if folder is None or not folder.is_dir():
            lines.append(f'  PROBLEM {name}: its agent {document["bot_id"]} is deleted or has no folder.')
            continue
        if owners.get(_identity(folder), (None,))[0] != agent['id']:
            lines.append(f'  PROBLEM {name}: another agent has the folder {folder}.')
            continue
        if agent['id'] != document['bot_id'] and document['id'] in shared:
            lines.append(f'  PROBLEM {name}: a page of a chat that a company has. Stop sharing it first.')
            continue
        target = Path(folder) / PAGES / document['key']
        if (_identity(folder), document['key']) in targets:
            lines.append(f'  PROBLEM {name}: the page {targets[_identity(folder), document["key"]]} gets the same folder '
                         f'{target}.')
            continue
        targets[_identity(folder), document['key']] = name
        try:
            existing = _place(Path(folder), document['key']) / META
            if target.exists() and not (existing.is_file() and _fields(existing)['id'] == document['id']):
                raise PageError(f'{target} holds files that are not this page.')
        except (OSError, ValueError) as error:
            lines.append(f'  PROBLEM {name}: {error}')
            continue
        row = db.execute('SELECT content FROM document_versions WHERE document_id=? AND version=?',
                         (document['id'], document['version'])).fetchone()
        note = '' if agent['id'] == document['bot_id'] else f'; a page of the chat {bot.get("name")}, now of its agent'
        note += '' if row else '; its version has no content, so the file is empty'
        lines.append(f'  move  {name}: -> {target / CONTENT[document["format"]]}{note}')
        plans.append((folder, dict(document, bot_id=agent['id']), row[0] if row else ''))
    if write_files and not any('PROBLEM' in line for line in lines):
        for folder, document, content in plans:
            write(folder, document, content, None if team else _photos(db, agents, document['bot_id']))
    return lines


def _photos(db, agents: dict, agent: str):
    """The photo reader of the command for index.html, as FilePages._index: a photo that the store keeps, of the agent or
    of one of its chats."""
    def photo(artifact_id: str) -> bytes | None:
        row = db.execute('SELECT data FROM artifacts WHERE id=?', (artifact_id,)).fetchone()
        owner = agents.get(json.loads(row[0]).get('bot_id')) or {} if row else {}
        if owner.get('_deleted') or (owner.get('chat_of') or owner.get('id')) != agent:
            return None
        found = db.execute('SELECT content FROM artifact_content WHERE id=?', (artifact_id,)).fetchone()
        return bytes(found[0]) if found else None
    return photo


def _back(db, agents: dict, home, write_rows: bool, team: bool = False) -> list[str]:
    """`--back` and its dry run: the file of each page becomes the current version of its row. A row without a file
    goes: its page was deleted while the pages were files. Return the lines, with PROBLEM for each reason to change
    nothing."""
    from .documents import KEPT_VERSIONS
    from .service_base import encoded
    owners = _owners(agents, home)
    lines, pages, ids = [], [], set()
    for bot_id, folder in owners.values():
        found, problems = scan(folder, False)
        lines += [f'  PROBLEM {problem}' for problem in problems]
        for page in found:
            content = read(folder, page['key'], page['format'], strict=True)
            if content is None:
                lines.append(f'  PROBLEM {folder / PAGES / page["key"]}: Coconuts cannot read its content file.')
                continue
            if page['id'] in ids:
                lines.append(f'  PROBLEM {folder / PAGES / page["key"]}: another page has the ID {page["id"]}.')
                continue
            ids.add(page['id'])
            pages.append((dict(page, bot_id=bot_id, size=len(content.encode())), content))
            lines.append(f'  back  {page["key"]} ({page["id"]}): version {page["version"]}')
    lines += [f'  PROBLEM {folder}: the folder of an agent is missing.' for _, folder in owners.values()
              if not Path(folder).is_dir()]
    live = {bot_id for bot_id, _ in owners.values()}
    for (data,) in db.execute('SELECT data FROM documents').fetchall():
        document = json.loads(data)
        if document['id'] in ids:
            continue
        agent = agents.get(document['bot_id']) or {}
        if (agent.get('chat_of') or document['bot_id']) not in live and not agent.get('_deleted') and agent:
            lines.append(f'  PROBLEM {document["key"]} ({document["id"]}): its agent has no folder, so Coconuts cannot '
                         'read its file.')
        else:
            lines.append(f'  drop  {document["key"]} ({document["id"]}): deleted while pages were files')
    if not write_rows or any('PROBLEM' in line for line in lines):
        return lines
    previous = {row[0] for row in db.execute('SELECT id FROM documents')}
    db.execute('DELETE FROM documents')
    db.executemany('DELETE FROM document_versions WHERE document_id=?', [(gone,) for gone in previous - ids])
    for document, content in pages:
        db.execute('INSERT INTO documents (id, data) VALUES (?, ?)', (document['id'], encoded(document)))
        db.execute('INSERT OR REPLACE INTO document_versions (document_id, version, content, created_at) '
                   'VALUES (?, ?, ?, ?)', (document['id'], document['version'], content, document['updated_at']))
        db.execute('DELETE FROM document_versions WHERE document_id=? AND version<=?',
                   (document['id'], document['version'] - KEPT_VERSIONS))
    db.execute('DELETE FROM settings WHERE key=?', (SETTING,))
    # The rows are the pages again, so the copy for a browser goes. page.md and page.json stay. A team-only Mac wrote
    # no copy, so it removes nothing.
    for _, folder in [] if team else owners.values():
        for found in scan(folder, False)[0]:
            target = Path(folder) / PAGES / found['key'] / INDEX
            if S_ISREG(_lstat(target)[0]):
                target.unlink()
    return lines


def run(data_dir, action=None, folders=()) -> str:
    """Without `action`, list what `--move` does and change nothing. `move` and `back` take the lock of the service
    (service_base.take_data_folder) for the whole command, so they refuse while Coconuts runs."""
    from .documents import SCHEMA
    root = Path(data_dir).expanduser()
    store = root / 'coconut.sqlite3'
    if not store.is_file():
        return f'No Coconuts store in {root}.'
    lock = None
    try:
        if action:
            lock = open(root / 'service.lock', 'a')
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 'Quit Coconuts on this Mac first (its service runs for this data folder). Run this again, then open Coconuts.'
        db = sqlite3.connect(store if action else f'{store.as_uri()}?mode=ro', uri=not action, isolation_level=None)
        try:
            if action:
                db.executescript(SCHEMA + 'CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);')
            on = enabled(db)
            agents, home, team = _homes(root, db)
            if folders and (on or action == 'back'):
                return '--back uses the folder that each agent has. Run it without --folder.'
            named = _named_folders(agents, folders, team)
            if isinstance(named, str):
                return named
            if action == 'back' or on and not action:
                if not on:
                    return 'The pages of this Mac are rows already. Nothing changed.'
                if action:
                    db.execute('BEGIN IMMEDIATE')
                lines = _back(db, agents, home, action == 'back', team)
                if action:
                    db.execute('ROLLBACK' if any('PROBLEM' in line for line in lines) else 'COMMIT')
                done = ('The pages are rows again. Their files stay.' if action else
                        'The pages are files. Run again with --back to write them back into the rows.')
            elif on:
                return 'The pages of this Mac are files already. Nothing changed.'
            else:
                lines = _move(db, agents, home, action == 'move', team)
                if action == 'move' and not any('PROBLEM' in line for line in lines):
                    db.execute('BEGIN IMMEDIATE')
                    db.executemany('UPDATE bots SET data=? WHERE id=?', [(json.dumps(agents[agent]), agent) for agent in named])
                    db.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (SETTING, 'true'))
                    db.execute('COMMIT')
                done = 'The pages are files now.' if action else 'Run again with --move to write these files.'
        finally:
            db.close()
    finally:
        if lock is not None:
            lock.close()
    if any('PROBLEM' in line for line in lines):
        done = 'Coconuts changed nothing. Fix each problem, then run this again.' if action else (
            f'{"--back" if on else "--move"} refuses until each problem is fixed.')
    count = sum(line.split()[0] in ('move', 'back') for line in lines)
    return '\n'.join([f'The pages of this {"team-only " if team else ""}Mac: {count}', *lines, done])


def _named_folders(agents: dict, folders, team: bool) -> list[str] | str:
    """Set the folder of each `--folder <agent>=<path>` on its agent in the `agents` dict, also for a dry run (run() writes `bots`). The IDs, or the reason to refuse."""
    from .service_base import ServiceError
    from .service import checked_folder
    named = []
    for text in folders:
        name, _, path = text.partition('=')
        found = [agent for agent in agents.values() if agent.get('name') == name]
        try:
            if not team or len(found) != 1:
                raise ServiceError(400, 'Name one agent of a team-only Mac as <agent>=<path>.')
            found[0]['folder'] = checked_folder(path)
            if taken(agents.values(), found[0]['id'], found[0]['folder']):
                raise ServiceError(409, 'Another agent has this folder.')
        except ServiceError as error:
            return f'--folder {text}: {error}'
        named.append(found[0]['id'])
    return named


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m coconut.page_files',
                                     description='Move the Library pages of every agent from the Coconuts store to files '
                                                 'in the agent folder, and back, with Coconuts stopped. Without a flag, '
                                                 'list what --move does.')
    parser.add_argument('--data-dir', required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--move', action='store_const', const='move', dest='action')
    group.add_argument('--back', action='store_const', const='back', dest='action')
    parser.add_argument('--folder', action='append', default=[], metavar='AGENT=PATH', help='a team-only Mac')
    args = parser.parse_args(arguments)
    print(run(args.data_dir, args.action, args.folder))
    return 0


if __name__ == '__main__':
    sys.exit(main())
