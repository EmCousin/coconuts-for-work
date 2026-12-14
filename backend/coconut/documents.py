"""Pages that an agent keeps in the Library of the phone.

A page belongs to the agent that saved it, under a key that the agent chooses. A save with the same key replaces the
content and adds a version, so an agent updates one page and never makes a copy of it. A page is Markdown, which
the phone draws natively, or HTML, which the phone shows in a closed web view with the design tokens of Coconuts.

An HTML page owns its look: its own fonts, colors, CSS and scripts, as any web page. The kit (kit/page.css) is only
its default. A save of HTML fails only when the page loads a file or uses the network, because a page is a closed
snapshot. The reason goes back to the agent, which then fixes the page. A save of Markdown always works, and its answer can have notes: what the page
can do better, for the rules that Coconuts can check exactly (page_notes). A page can end on a date. After that
date the Library no longer shows it. The person can pin a page, and the Library shows the pinned pages first.

This module imports only the standard library at its top, so the gateway plugin can load its schemas
.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, time as day_time, timedelta, timezone
from html.parser import HTMLParser

SCHEMA = '''
CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS documents_key ON documents
    (json_extract(data,'$.bot_id'), json_extract(data,'$.key'));
CREATE TABLE IF NOT EXISTS document_versions (document_id TEXT NOT NULL, version INTEGER NOT NULL,
    content TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY (document_id, version));
'''
FORMATS = ('markdown', 'html')
KEY = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
KEY_RULE = 'key must be 1 to 64 lowercase letters, digits and hyphens, for example signups-daily.'
MAX_CONTENT = 512 * 1024
MAX_TITLE = 120
MAX_SUMMARY = 200
KEPT_VERSIONS = 10
LONGEST_LIFE = timedelta(days=366)
# The audience of a page: "team" sends the page to each space of its agent (team_pages.py).
AUDIENCES = ('private', 'team')

# The page rules of HTML read only the code of a page, which an HTML parser finds: the CSS of its <style> elements
# and style attributes, its scripts and event attributes, and its tags. They are about loads only: the look of an
# HTML page is its own (fonts, colors, classes, any CSS and any script). The text of
# the page can say anything, for example "PR #377", "Last fetch: 10:00" or 'style="color:red"'. The content security
# policy of the phone is the real guard against loads. These rules tell the agent what to fix.
_UNREADABLE = ('The page has HTML that Coconuts cannot read. Write plain HTML: give each tag its end, and remove '
               'sections such as <![...]>.')
_FILE = 'The page loads another file. Coconuts gives d3 and Plot to each page. Put everything else in the page.'
_NETWORK = 'The page loads something from the network. Pages have no network access. Put the data in the page.'
_FILE_TAGS = {'link', 'iframe', 'object', 'embed', 'base', 'frame', 'applet'}
_LOAD_ATTRIBUTES = {'src', 'srcset', 'poster', 'action', 'data', 'href', 'xlink:href', 'background'}
_REMOTE = re.compile(r'^\s*(?:[a-z][a-z0-9+.-]*:)?//', re.I)
# (the part of the page, the pattern, the reason). "css" is the text of each <style> element and style attribute
# without its selectors, and "scripts" the text of each script and event attribute without its comments. "code" is both.
HTML_RULES = (
    ('code', re.compile(r'@import\b|url\(\s*[\'"]?\s*(?:[a-z][a-z0-9+.-]*:)?//', re.I), _NETWORK),
    ('scripts', re.compile(r'\bfetch\s*\(|\b(?:XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts)\b|'
                           r'\bimport\s*\('),
     'The page script uses the network. Pages have no network access. Put the data in the page.'),
)
# A string or a comment of a script. The strings stay, so a // in a string is not a comment.
_SCRIPT_TOKENS = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?(?:\*/|$)',
                            re.S)


# An expression without its "}" runs to the end of the string. With a "}" that must come, a template string with
# many "${" took more than 30 seconds to check, because each "${" read to the end of the string again.
_TEMPLATE_EXPRESSION = re.compile(r'\$\{[^}]*\}?')
_COMMENT = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)


def _script_code(script: str) -> str:
    """A script without its comments, also the comments of the ${...} expressions of a template string."""
    def kept(match):
        text = match.group(1)
        if text is None:
            return ' '
        if text.startswith('`'):
            return _TEMPLATE_EXPRESSION.sub(lambda expression: _COMMENT.sub(' ', expression.group(0)), text)
        return text
    return _SCRIPT_TOKENS.sub(kept, script)


def _declarations(css: str) -> str:
    """CSS without its selectors, in one pass: the text before each { goes. An ID selector such as #add is not a
    color, and a class such as .red is not a color name."""
    parts = re.split(r'([{};])', css)
    return ''.join('' if index + 1 < len(parts) and parts[index + 1] == '{' else part
                   for index, part in enumerate(parts))


class _PageCode(HTMLParser):
    """The code of a page, in the parts of HTML_RULES, and the reasons that its tags give."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = {'css': [], 'scripts': []}
        self.reasons = []
        self.element = None

    def handle_starttag(self, tag, attributes):
        self.element = tag if tag in ('style', 'script') else None
        if tag in _FILE_TAGS or (tag == 'script' and any(name == 'src' for name, _ in attributes)):
            self.reasons.append(_FILE)
        for name, value in attributes:
            value = value or ''
            if name == 'style':
                self.parts['css'].append(_declarations(value))
            elif name.startswith('on'):
                self.parts['scripts'].append(_script_code(value))
            elif name in _LOAD_ATTRIBUTES and name != 'href' and any(
                    _REMOTE.match(part) for part in value.split(',')):
                self.reasons.append(_NETWORK)
            elif name in ('href', 'xlink:href') and tag not in ('a',) and _REMOTE.match(value):
                self.reasons.append(_NETWORK)

    handle_startendtag = handle_starttag

    def handle_endtag(self, tag):
        self.element = None

    def handle_data(self, data):
        if self.element == 'script':
            self.parts['scripts'].append(_script_code(data))
        elif self.element == 'style':
            self.parts['css'].append(_declarations(data))


def page_problems(content: str, kit: bool = False) -> list[str]:
    """The page rules that an HTML document breaks, each reason once: a load of a file, or a use of the network.
    The look of the page is not a rule. `kit` is kept for the callers and has no effect.

    The HTML parser of Python can raise on some markup, for example an AssertionError for a marked section with an
    unknown keyword such as <![foo]> on some versions. That is a problem of the page, not of the service: a local save
    answers 400 with the reason, and a space page with that markup is not valid.
    """
    page = _PageCode()
    try:
        page.feed(content)
        page.close()
    except Exception:
        return [_UNREADABLE]
    parts = dict(page.parts, code=page.parts['css'] + page.parts['scripts'])
    problems = list(dict.fromkeys(page.reasons))
    for part, pattern, reason in HTML_RULES:
        if reason not in problems and any(pattern.search(text) for text in parts[part]):
            problems.append(reason)
    return problems


# The notes of a save: what a Markdown page can do better, for five rules that the lines of the page show without a
# guess. A note never blocks a save. When in doubt there is no note: each rule of the reader below can only remove a
# note, never add one. A note is one fixed sentence for each rule. It names no place and repeats no text of the page.
#
# The work has a bound by design. page_notes reads only the first MOST_LINES lines of the first MOST_CHARACTERS
# characters, cuts each line to LONGEST_LINE characters, and makes one pass over these lines with plain string
# methods. No step calls itself, and the result depends only on the page.
MOST_NOTES = 3
MOST_LINES = 2000
LONGEST_LINE = 1000
MOST_CHARACTERS = 200_000
LONGEST_HEADER = 16
LONGEST_CALLOUT = 300
LONGEST_TITLE = 40
FEWEST_COLUMNS = 4
FEWEST_ROWS = 3
FEWEST_DASHES = 2
NOTE_CALLOUT = 'A callout holds one or two sentences. Make it shorter, and put the rest in the page.'
NOTE_TITLE = 'A callout title is a short name, as "Refunds". Put the sentence on the next line of the callout.'
NOTE_HEADER = 'A column header is longer than 16 characters. Make it shorter.'
NOTE_NAME = 'Each row of a table starts with the same text. Put the column that names each row first.'
NOTE_DASHES = 'A table cell or a list item packs several facts with dashes. Give each fact its own column.'
_CALLOUT_KINDS = ('[!NOTE]', '[!TIP]', '[!IMPORTANT]', '[!WARNING]', '[!CAUTION]')
# Only an em dash between spaces: an en dash between spaces is the sign of a range, as in "Mon – Fri".
_DASH = ' — '
# The marks of Markdown and HTML that a header cell can show fewer of than it has. _shown leaves them out.
_HIDDEN = '*_~`[]!<>'


def _cut(content: str) -> tuple[list[str], set[int]]:
    """The lines that the notes read: the first MOST_LINES lines of the first MOST_CHARACTERS characters, each cut to
    LONGEST_LINE characters, and the numbers of the lines that the cut made shorter. The last line counts as cut when
    the page goes on after the cut, because the reader cannot see what follows it."""
    head = content[:MOST_CHARACTERS]
    lines = head.split('\n', MOST_LINES)
    more = len(lines) > MOST_LINES or len(content) > MOST_CHARACTERS
    lines = lines[:MOST_LINES]
    cut = {index for index, line in enumerate(lines) if len(line) > LONGEST_LINE}  # At most MOST_LINES lines.
    if more:
        cut.add(len(lines) - 1)
    return [line[:LONGEST_LINE] for line in lines], cut


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(' '))


def _opens_code(line: str) -> bool:
    """Whether a line can open code that the reader cannot skip: a tab or four spaces first, or a fence with an
    indent, as in a list item, or after quote marks, as in a callout."""
    if line.startswith('\t') or _indent(line) >= 4:
        return True
    text = line.lstrip(' >')
    return len(text) < len(line) and _fence(text) is not None


def _fence(line: str) -> str | None:
    """The marks of an opening fence of CommonMark at the start of a line, or None: three backticks or more, with no
    backtick in the rest of the line, or three tildes or more. "```x``` draws a graph" is inline code, no fence."""
    mark = line[:1]
    if mark not in ('`', '~'):
        return None
    marks = line[:len(line) - len(line.lstrip(mark))]
    if len(marks) < 3 or mark == '`' and '`' in line[len(marks):]:
        return None
    return marks


def _closes(line: str, marks: str) -> bool:
    """Whether a line is the closing fence of an opening fence: after at most three spaces, only its mark, at least as
    many as the opening fence, then only spaces."""
    text = line.lstrip(' ')
    return len(line) - len(text) <= 3 and text.startswith(marks) and not text.rstrip(' ').strip(marks[0])


def _shown(cell: str) -> int:
    """The fewest characters that a header cell can show: without the marks of _HIDDEN, without the address or label
    of a link ("(...)" or "[...]" right after "]"), without the text of a photo ("![...]"), and with an entity
    ("&...;") as one character. The cell shows at least this many characters, so a note on it is true. Errs toward
    no note."""
    count = index = 0
    while index < len(cell):  # One cell of one cut line: at most LONGEST_LINE characters.
        char = cell[index]
        if index and (char in '([' and cell[index - 1] == ']' or char == '[' and cell[index - 1] == '!'):
            end = cell.find(')' if char == '(' else ']', index)
            index = len(cell) if end < 0 else end + 1
            continue
        if char == '&':
            end = cell.find(';', index, index + 33)
            if end > index:
                count, index = count + 1, end + 1
                continue
        count += char not in _HIDDEN
        index += 1
    return count


def _list_item(line: str) -> str | None:
    """The text of a list item for the dash rule: "- ", "* ", "+ ", or digits and ". " after at most three spaces."""
    if _indent(line) > 3:
        return None
    text = line.strip()
    if text[:2] in ('- ', '* ', '+ '):
        return text[2:]
    digits = len(text) - len(text.lstrip('0123456789'))
    return text[digits + 2:] if digits and text[digits:digits + 2] == '. ' else None


def _packed(text: str) -> bool:
    """Whether a text joins several facts with em dashes. A text with a link can hide its dashes in the title or the
    address of the link, so it counts as not packed. Errs toward no note."""
    return '](' not in text and text.count(_DASH) >= FEWEST_DASHES


def _cells(line: str) -> list[str]:
    """The cells of a table line that starts with "|". A pipe in code or after a backslash would split a cell wrongly,
    so a table with a backtick or a backslash gives no note."""
    cells = line.strip()[1:].split('|')  # One cut line: at most LONGEST_LINE cells.
    if not cells[-1].strip():
        cells.pop()
    return [cell.strip() for cell in cells]


def _is_delimiter(line: str) -> bool:
    text = line.strip()
    return _indent(line) <= 3 and text.startswith('|') and '-' in text and not text.strip('|-: ')


def _callout_notes(lines: list[str]) -> bool:
    """Whether a callout holds a list item or more than LONGEST_CALLOUT characters. The lines are a run of quote lines
    after the line of the mark. A list item here is "- ", "* ", "+ ", "1. " or "1) ": a wrapped line can start with
    another number, as "46. That is the first time." Errs toward no note."""
    size = 0
    for line in lines:  # At most MOST_LINES lines.
        text = line.lstrip(' >').strip()
        is_break = not text.replace(' ', '').strip('-*_')
        if (text[:2] in ('- ', '* ', '+ ') or text[:3] in ('1. ', '1) ')) and not is_break:
            return True
        size += len(text)
    return size > LONGEST_CALLOUT


def _callout_title(line: str) -> str:
    """The title of a callout on the line of its mark, as page.js reads it: the text after "]" up to the first inline
    element. Inline Markdown (emphasis, code, a link, a photo, struck text) starts an element, and the rest of the line
    is the body. The cut is at the first character that can start one, so the title shows at least this text. A link
    with no marks (an address, a mail address) can start earlier in its word: a line with one has no title to note."""
    text = line.lstrip(' >').split(']', 1)[1] if ']' in line else ''
    if re.search(r'https?:|www\.|@', text, re.I):
        return ''
    return re.split(r'!?\[|[*_`~<]', text, maxsplit=1)[0].strip()


def _table_notes(lines: list[str], unsure: bool) -> tuple[bool, bool, bool]:
    """The notes of one table: a long header, the same first cell in each row, a packed cell. The lines are its header,
    its delimiter and its body. A table that the reader cannot be sure of gives no note."""
    head = _cells(lines[0])
    if unsure or any('`' in line or '\\' in line for line in lines) or len(head) != len(_cells(lines[1])):
        return False, False, False
    long = any(_shown(cell) > LONGEST_HEADER for cell in head)
    rows = lines[2:]
    # The first cell of each row, and the cells of a row only when the row has two dashes. At most MOST_LINES rows.
    firsts = {row.strip()[1:].split('|', 1)[0].strip() for row in rows}
    same = len(head) >= FEWEST_COLUMNS and len(rows) >= FEWEST_ROWS and len(firsts) == 1 and '' not in firsts
    packed = any(_packed(cell) for row in rows if row.count(_DASH) >= FEWEST_DASHES for cell in _cells(row))
    return long, same, packed


def _notes(content: str) -> list[str]:
    """The notes of a Markdown page, in the order of the rules, each at most once: a callout, the title of a callout, a
    header, the names of the rows, dashes."""
    lines, cut = _cut(content)
    found = set()
    index = 0
    after_code = False
    while index < len(lines):  # At most MOST_LINES lines; each line is read in one step below.
        line = lines[index]
        if _opens_code(line):
            # The reader stops at code that it cannot skip, and reads nothing after it. Errs toward no note.
            break
        marks = _fence(line)
        if marks is not None:
            # A complete fenced block, such as a chart, is skipped. A fence without its closing fence in the cut hides
            # the rest of the page. The line after the closing fence starts as after a blank line.
            end = next((number for number in range(index + 1, len(lines)) if _closes(lines[number], marks)), len(lines))
            index, after_code = end + 1, True
            continue
        start = index == 0 or after_code or not lines[index - 1].strip()
        after_code = False
        if _indent(line) <= 3 and line.lstrip(' ').startswith('>'):
            # A quote: a run of lines that start with ">", which ends at the first other line. It is a callout only
            # when it starts the page or follows a blank line, and its first line starts with a mark.
            end = index
            while end < len(lines) and _indent(lines[end]) <= 3 and lines[end].lstrip(' ').startswith('>'):
                end += 1
            if any(_opens_code(text) for text in lines[index:end]):
                break
            mark = line.lstrip(' >').strip().upper()
            if start and mark.startswith(_CALLOUT_KINDS) and _callout_notes(lines[index + 1:end]):
                found.add(NOTE_CALLOUT)
            # The title is on the line of the mark, up to inline Markdown. page.js shows a long one as text under the
            # name of its kind when the callout has no other text, but a title is a name.
            if start and mark.startswith(_CALLOUT_KINDS) and _shown(_callout_title(line)) > LONGEST_TITLE:
                found.add(NOTE_TITLE)
            index = end
            continue
        if line.lstrip(' ').startswith('|') and index + 1 < len(lines) and _is_delimiter(lines[index + 1]):
            # A table: a header, its delimiter, then body lines that start with "|". A table that the cut shortened,
            # or with a line of text right under it (marked reads it as a row), gives no note.
            end = index + 2
            while end < len(lines) and _indent(lines[end]) <= 3 and lines[end].lstrip(' ').startswith('|'):
                end += 1
            unsure = (any(number in cut for number in range(index, end))
                      or end < len(lines) and bool(lines[end].strip()))
            long, same, packed = _table_notes(lines[index:end], unsure)
            found.update(note for note, hit in ((NOTE_HEADER, long), (NOTE_NAME, same), (NOTE_DASHES, packed)) if hit)
            index = end
            continue
        item = _list_item(line)
        if item is not None and _packed(item):
            found.add(NOTE_DASHES)
        index += 1
    return [note for note in (NOTE_CALLOUT, NOTE_TITLE, NOTE_HEADER, NOTE_NAME, NOTE_DASHES)
            if note in found][:MOST_NOTES]


def page_notes(page_format: str, content: str) -> list[str]:
    """What a Markdown page can do better, at most MOST_NOTES notes in the order of the rules. An HTML page gets no notes.
    The function never raises: a note never stops a save."""
    if page_format != 'markdown' or not isinstance(content, str):
        return []
    try:
        return _notes(content)
    except Exception:
        return []


def _with_notes(answer: dict, notes: list[str]) -> dict:
    """The answer of a save, with its notes when it has some."""
    return dict(answer, notes=notes) if notes else answer


def end_time(value: str, current: datetime) -> str:
    """The end of a temporary page as UTC text. A date without a time ends at the end of that day on the Mac,
    and a time without a zone is the time of the Mac. Raise ValueError with the reason for the agent."""
    text = value.strip()
    try:
        if len(text) == 10:
            moment = datetime.combine(datetime.fromisoformat(text).date(), day_time.max).astimezone()
        else:
            moment = datetime.fromisoformat(text.replace('Z', '+00:00'))
            moment = moment.astimezone() if moment.tzinfo is None else moment
    except ValueError:
        raise ValueError('expires_at must be a date (YYYY-MM-DD) or an ISO 8601 time.') from None
    if moment <= current:
        raise ValueError('expires_at must be in the future.')
    if moment - current > LONGEST_LIFE:
        raise ValueError('expires_at must be within one year. Omit it for a page that stays.')
    return moment.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def expired(page: dict, current: str) -> bool:
    return bool(page.get('expires_at')) and page['expires_at'] <= current


def page_key(arguments: dict) -> str:
    """The key of a page in the arguments of a save, or of a delete of the tooling, or the reason to refuse it."""
    from .service_base import ServiceError
    key = arguments.get('key')
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ServiceError(400, KEY_RULE)
    return key


def page_to_save(arguments: dict, agent: bool = False) -> tuple[str, str, str, str, str | None]:
    """The key, title, format, content and summary of a page, or the reason to refuse it. The tools of an agent turn
    and the tooling of the Mac save a page through this, so both follow the page rules."""
    from .service_base import ServiceError, require_text
    key = page_key(arguments)
    page_format, content = arguments.get('format'), arguments.get('content')
    title = require_text(arguments, 'title', MAX_TITLE)
    if page_format not in FORMATS:
        raise ServiceError(400, 'format must be markdown or html.')
    if not isinstance(content, str) or not content.strip():
        raise ServiceError(400, 'content must not be empty.')
    if len(content.encode()) > MAX_CONTENT:
        raise ServiceError(413, 'content must be at most 512 KB. Keep less data in the page.')
    summary = arguments.get('summary')
    if summary is not None and (not isinstance(summary, str) or len(summary) > MAX_SUMMARY):
        raise ServiceError(400, f'summary must contain at most {MAX_SUMMARY} characters.')
    if page_format == 'html':
        problems = page_problems(content, kit=agent)
        if problems:
            raise ServiceError(400, 'Coconuts did not save the page. ' + ' '.join(problems))
    return key, title, page_format, content, summary


def page_end(arguments: dict, current: datetime):
    """The end date of a page as UTC text: the new one, None to remove it, or ... to keep the one it has, which is
    what an omitted expires_at means."""
    from .service_base import ServiceError
    if 'expires_at' not in arguments:
        return ...
    ends = arguments.get('expires_at')
    if ends is not None and not isinstance(ends, str):
        raise ServiceError(400, 'expires_at must be a date (YYYY-MM-DD) or an ISO 8601 time.')
    try:
        return end_time(ends, current) if isinstance(ends, str) and ends.strip() else None
    except ValueError as error:
        raise ServiceError(400, str(error)) from None


class RowPages:
    """The pages of a Mac with `pages_in_files` off: the rows `documents` and `document_versions`. page_files.FilePages
    has the same methods for the files. The caller holds the service lock for a write."""

    def __init__(self, service):
        self.service = service
        self.db = service.db

    def all(self) -> list[dict]:
        return self.service._all('documents')

    def get(self, page_id) -> dict | None:
        row = self.db.execute('SELECT data FROM documents WHERE id=?', (page_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def of_bot(self, bot_id: str, reader: bool = False) -> list[dict]:
        rows = self.db.execute("SELECT data FROM documents WHERE json_extract(data,'$.bot_id')=?", (bot_id,))
        return [json.loads(row[0]) for row in rows.fetchall()]

    def of_key(self, bot_id: str, key: str) -> dict | None:
        row = self.db.execute("SELECT data FROM documents WHERE json_extract(data,'$.bot_id')=? "
                              "AND json_extract(data,'$.key')=?", (bot_id, key)).fetchone()
        return json.loads(row[0]) if row else None

    def content(self, page: dict) -> str | None:
        """The content of the version of a page, or None when that version is gone."""
        row = self.db.execute('SELECT content FROM document_versions WHERE document_id=? AND version=?',
                              (page['id'], page['version'])).fetchone()
        return row[0] if row else None

    def put(self, page: dict) -> None:
        self.service._put('documents', page)

    def save(self, page: dict, content: str) -> None:
        """Write a new version of a page, and keep its newest KEPT_VERSIONS versions."""
        self.service._put('documents', page)
        self.db.execute('INSERT INTO document_versions(document_id, version, content, created_at) '
                        'VALUES (?, ?, ?, ?)', (page['id'], page['version'], content, page['updated_at']))
        self.db.execute('DELETE FROM document_versions WHERE document_id=? AND version<=?',
                        (page['id'], page['version'] - KEPT_VERSIONS))

    def remove(self, page: dict) -> None:
        self.db.execute('DELETE FROM document_versions WHERE document_id=?', (page['id'],))
        self.db.execute('DELETE FROM documents WHERE id=?', (page['id'],))


class Documents:
    """The pages of the agents: the tools of an agent turn, the tooling of the Mac and the routes of the phone."""

    @property
    def _pages(self):
        """The one place that chooses the store of the pages: the files when this Mac has the setting
        `pages_in_files` (page_files.py), else the rows. The setting changes only while Coconuts is stopped, so the
        service reads it once. A read view is a copy of the service, so it keeps the answer."""
        from .page_files import FilePages, enabled
        if '_pages_in_files' not in self.__dict__:
            # A request thread can ask first, and the store has one connection for each lock.
            with self.lock:
                self.__dict__['_pages_in_files'] = enabled(self.db)
        return (FilePages if self.__dict__['_pages_in_files'] else RowPages)(self)

    def _now(self) -> str:
        """The time of the store."""
        from .service_base import now
        return now()

    def publish_page(self, bot_id: str, arguments: dict) -> dict:
        """A page that the tooling of the Mac keeps for an agent, without a turn.

        No turn asked for the page, so no message of a chat names it: the person finds it in the Library. A save that
        changes nothing writes nothing, because the tooling runs on a timer and the page should keep its version
        until its content really changes.
        """
        from .service_base import ServiceError
        key, title, page_format, content, summary = page_to_save(arguments, agent=True)
        ends = page_end(arguments, datetime.now(timezone.utc))
        notes = page_notes(page_format, content)
        with self.transaction():
            agent = self._get('bots', bot_id)
            if agent['archived'] or agent.get('_deleted'):
                raise ServiceError(409, 'The agent is archived or deleted.')
            page = self._pages.of_key(bot_id, key)
            audience = self._page_audience(arguments, page, (key, title, page_format, content, summary))
            if (page is not None and not expired(page, self._now())
                    and self._page_is_like(page, title, page_format, content, summary, ends, audience)):
                return _with_notes({'status': 'unchanged', 'key': key, 'version': page['version'],
                                    'expires_at': page.get('expires_at')}, notes)
            page, _ = self._store_page(agent, key, title, page_format, content, summary, ends, audience)
        return _with_notes({'status': 'saved', 'key': key, 'version': page['version'],
                            'expires_at': page.get('expires_at')}, notes)

    def _page_audience(self, arguments: dict, document: dict | None, page: tuple) -> str | None:
        """The audience of a save: the one of the arguments, else the one of the existing page, else private.

        A space page must fit in one entry of the log, so the save refuses a page that does not fit, and the agent can
        make it smaller.
        """
        from .service_base import ServiceError
        from .team_pages import WIDEST, WIDEST_BOT, page_entry, payload_problem
        audience = arguments.get('audience')
        if audience == 'people':
            # The word that a person reads and types. The stored value and each answer keep `team`.
            audience = 'team'
        if audience is None:
            audience = (document or {}).get('audience', 'private')
        elif audience not in AUDIENCES:
            raise ServiceError(400, 'audience must be private or people.')
        if audience == 'team':
            key, title, page_format, content, summary = page
            # The agent, the version and the end date of the entry are not known yet, so the check takes the longest.
            problem = payload_problem(page_entry(
                dict(WIDEST, key=key, title=title, format=page_format, summary=summary), content, WIDEST_BOT))
            if problem:
                raise ServiceError(413, f'Coconuts did not save the page for the people of the company. {problem}')
        return audience

    def _page_is_like(self, page: dict, title: str, page_format: str, content: str, summary: str | None,
                      ends, audience: str) -> bool:
        """Whether the page of a key is already what the tooling would write. An omitted end date keeps the end date
        of the page, so only an end date that differs from the stored one is a change."""
        return ((ends is ... or ends == page.get('expires_at'))
                and audience == page.get('audience', 'private')
                and page['title'] == title and page['format'] == page_format
                and (page.get('summary') or '') == (summary or '').strip()
                and (self._pages.content(page) or '') == content)

    def unpublish_page(self, bot_id: str, arguments: dict) -> dict:
        """A page that the tooling of the Mac deletes for an agent, without a turn (DELETE /v1/gateway/document).

        The delete removes the page with all its versions, as a delete from the phone does, also when the page
        has ended. A key without a page answers "absent" and writes nothing, so the tooling can repeat a delete.
        """
        from .service_base import ServiceError
        key = page_key(arguments)
        with self.transaction():
            agent = self._get('bots', bot_id)
            if agent['archived'] or agent.get('_deleted'):
                raise ServiceError(409, 'The agent is archived or deleted.')
            page = self._pages.of_key(bot_id, key)
            if page is None:
                return {'status': 'absent', 'key': key}
            self._remove_page(page, None)
        return {'status': 'deleted', 'key': key}

    def _store_page(self, agent: dict, key: str, title: str, page_format: str, content: str, summary: str | None,
                    expires, audience: str | None = None, task_id: str | None = None) -> tuple[dict, bool]:
        """Create the page of the key, or add a version to it, with its version record and its event. task_id is the
        turn that asked for the page, or None for a page that the tooling of the Mac keeps. The caller holds the
        transaction and returns the page and whether the save created it."""
        from .service_base import uid
        current = self._now()
        page = self._pages.of_key(agent['id'], key)
        created = page is None
        if created:
            page = dict(id=uid(), bot_id=agent['id'], key=key, version=0, created_at=current)
        elif expired(page, current):
            # A save brings back an ended page. Its old end date would hide it again at once.
            page['expires_at'] = None
        # The sync of the team log writes the page entries. A save does not call the relay, because it holds the
        # transaction (team_pages.py).
        if 'team' in (audience, page.get('audience')):
            self.team_wake()
        # Only a space page has the field, so the rows of a private page stay as they were.
        if audience == 'private':
            page.pop('audience', None)
        elif audience == 'team':
            page['audience'] = audience
        page.update(title=title, format=page_format, summary=(summary or '').strip() or None,
                        version=page['version'] + 1, updated_at=current, task_id=task_id,
                        size=len(content.encode()))
        if expires is not ...:
            page['expires_at'] = expires
        self._pages.save(page, content)
        self._event('document.created' if created else 'document.updated', page, agent['id'], task_id)
        return page, created

    def _remove_page(self, page: dict, task_id: str | None):
        if page.get('audience') == 'team':
            # The next pass of the space sync deletes the page entry.
            self.team_wake()
        self._pages.remove(page)
        self._event('document.deleted', {'id': page['id']}, page['bot_id'], task_id)

    def _remove_agent_pages(self, bot_id: str):
        """The pages of a deleted agent go with it. The files of a chat are the pages of its agent, so they stay. The
        caller holds the transaction."""
        for page in self._pages.of_bot(bot_id):
            self._remove_page(page, None)
