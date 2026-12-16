"""Pages that a member marked public: they open for anyone with the link, at `<space>.<zone>/<page key>`. The zone
is the one of the public pages of the company file (company.py, `relay.public_pages_domain`).

The rule: only a member of the space makes a page public, with the app (`PATCH /v1/documents/<id>` with `{public}`,
team_phone_pages.py). An agent has no route for it, and a save of a page, by an agent or by a tool of this Mac, never
changes it. A page that no member marked is not public, and a new space or a new page starts private.

The relay holds sealed bytes only (docs/team-log.md), and a public page is the one readable thing that it holds, so this
Mac keeps its side small and derived, as TeamPages does:

- `public_pages` (space, key) is the choice of the members. Nothing else decides.
- `public_sent` (space, key, digest) is what this Mac last sent to the relay: a copy of the file, so an unchanged page
  is not sent again.
- A pass (`_team_public`, after `_team_publish`) makes the relay equal to the choice: it sends each marked page that
  the space still shows, and deletes each copy that is no longer wanted. A page that is gone, that its agent made private,
  or whose agent is no longer shared with the space loses its mark, so the same key on a new page starts private.

The file is the one of the app (page_index.page): the page kit, a frame that cannot load anything, no outside file. A
photo of a page is not on the web copy, because no photo leaves this Mac for a link (the placeholder of page_index).
A page whose file is over MAX_FILE, for example one with a Mermaid diagram, cannot be public.
"""
from __future__ import annotations

import hashlib
import logging
import re

from . import company
from .team_relay import TeamRelayError
from .team_store import ACTIVE
from .service_base import ServiceError

log = logging.getLogger(__name__)

# Hosts of the domain that another Worker answers (www is the site), so a space never gets them (relay RESERVED_SLUGS).
RESERVED_SLUGS = {'www'}
# The limit of the relay (relay/src/published.js MAX_HTML), in bytes.
MAX_FILE = 1500 * 1024
SCHEMA = '''
CREATE TABLE IF NOT EXISTS public_pages (room TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY (room, key));
CREATE TABLE IF NOT EXISTS public_sent (room TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
    PRIMARY KEY (room, key));
'''


def space_slug(name: str) -> str:
    """The subdomain of a space: its name in lowercase letters, digits and hyphens, at most 39 characters."""
    slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:39].strip('-')
    if slug in RESERVED_SLUGS:
        return f'{slug}-space'
    return slug or 'space'


def public_url(name: str, key: str) -> str:
    return f'https://{space_slug(name)}.{company.pages_domain()}/{key}'


class PublicPages:
    def _init_public_pages(self):
        for statement in SCHEMA.strip().split(';'):
            if statement.strip():
                self.db.execute(statement)

    def _public_keys(self, room: str) -> set[str]:
        with self.lock:
            return {row[0] for row in self.db.execute('SELECT key FROM public_pages WHERE room=?', (room,))}

    def _public_file(self, view: dict, content: str) -> str:
        from .page_index import page as page_html
        html = page_html(view, content, None, app=False)
        if len(html.encode()) > MAX_FILE:
            raise ServiceError(413, 'This page is too large to be public. A page with a Mermaid diagram or large '
                                    'charts cannot be.')
        return html

    def _phone_set_public(self, space: str, member: str, value: str, data: dict) -> dict:
        """PATCH /v1/documents/<id> with `{public}`: a member makes a page public, or private again. The page is as
        the phone shows it, with `public` and `public_url`. The pass sends or deletes the copy at once."""
        public = data.get('public')
        if not isinstance(public, bool):
            raise ServiceError(400, 'public must be true or false.')
        with self.lock:
            room = self.team_store.room(space)
        if public and room is not None and not room['relay']:
            raise ServiceError(409, 'Pages in a local company cannot be made public.')
        found = self._phone_find(space, member, value)
        if found is None:
            from .team_phone_pages import NOT_FOUND
            raise ServiceError(404, NOT_FOUND)
        view, content = found
        if public:
            self._public_file(view, content)
        with self.transaction():
            if public:
                self.db.execute('INSERT OR IGNORE INTO public_pages (room, key) VALUES (?, ?)', (space, view['key']))
            else:
                self.db.execute('DELETE FROM public_pages WHERE room=? AND key=?', (space, view['key']))
        self.team_wake()
        return dict(view, public=public, public_url=public_url(view['team']['name'], view['key']) if public else None)

    def _public_wanted(self, room: str) -> dict[str, tuple[dict, str]]:
        """The marked pages that the space shows now: key -> (the page as the phone shows it, its content). The newest
        page of a key wins, as a read by key does."""
        marked = self._public_keys(room)
        found: dict[str, tuple[dict, str]] = {}
        if not marked:
            return found
        with self.lock:
            scope = self._phone_scope(room)
            for page in self._pages.all():
                view = self._phone_shown(room, scope, page)
                if view is None or view['key'] not in marked:
                    continue
                if view['key'] in found and found[view['key']][0]['updated_at'] >= view['updated_at']:
                    continue
                content = self._pages.content(page)
                if content is not None:
                    found[view['key']] = (view, content)
        return found

    def _team_public(self, room: str) -> None:
        """Make the public copies at the relay equal to the choice of the members (see the top of this file)."""
        with self.lock:
            space = self.team_store.room(room)
            sent = {row[0]: row[1] for row in self.db.execute('SELECT key, digest FROM public_sent WHERE room=?', (room,))}
        if space is None or space['state'] != ACTIVE or not space['relay']:
            return
        marked = self._public_keys(room)
        if not marked and not sent:
            return
        wanted = self._public_wanted(room)
        with self.transaction():
            # A mark of a page that the space no longer shows is dropped, so a new page of that key starts private.
            for key in marked - set(wanted):
                self.db.execute('DELETE FROM public_pages WHERE room=? AND key=?', (room, key))
        from . import team_keys
        token = team_keys.read(self.root, room)['token']
        slug = space_slug(space['name'])
        for key in sorted(set(sent) - set(wanted)):
            try:
                self.team_relay.unpublish(space['relay'], room, token, slug, key)
            except TeamRelayError as error:
                if error.temporary or error.status in (401, 404):
                    raise
                log.warning('coconut.public room %s: the relay refused to delete a public page, status %s.',
                            room[:8], error.status)
            with self.transaction():
                self.db.execute('DELETE FROM public_sent WHERE room=? AND key=?', (room, key))
        for key, (view, content) in sorted(wanted.items()):
            try:
                html = self._public_file(view, content)
            except ServiceError as error:
                log.warning('coconut.public room %s: a public page cannot be sent. %s', room[:8], error)
                continue
            digest = hashlib.sha256(html.encode()).hexdigest()
            if sent.get(key) == digest:
                continue
            try:
                self.team_relay.publish(space['relay'], room, token, slug, key, html)
            except TeamRelayError as error:
                if error.temporary or error.status in (401, 404):
                    raise
                # 409: another space owns the slug. 413: the relay holds no more pages for it. A new save tries again.
                log.warning('coconut.public room %s: the relay refused a public page, status %s.', room[:8], error.status)
                continue
            with self.transaction():
                self.db.execute('INSERT INTO public_sent (room, key, digest) VALUES (?, ?, ?) '
                                'ON CONFLICT(room, key) DO UPDATE SET digest=excluded.digest', (room, key, digest))
