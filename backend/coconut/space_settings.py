"""The settings of a space: what the company shows its people. The company sets them, and each member's phone follows.

Two things are settings of a space:

1. Its layouts. A layout is a whole arrangement of the app with a name: the tabs of the bar in their order, or the one
   bar. The company gives a few of them, and one is the default. The only choice of a member is which of them to use
   (`layout` of the member's own `layout.json`, arrangement.py). They are in the space's file `layout.json`, in the
   folder of the space (the folder of its starter agent, TeamPhoneFiles._space_layout_folder), the one home of the tabs:

       {"layouts": [{"id": "default", "name": "Default", "oneBar": false, "tabs": [
                        {"kind": "page", "name": "Finance", "symbol": "chart.xyaxis.line", "key": "grow"},
                        {"kind": "chat", "name": "Chat", "symbol": ""}]},
                    {"id": "one-bar", "name": "One bar", "oneBar": true, "tabs": []}],
        "default": "default",
        "tabs": [...]}

   A tab is a page (`kind` "page", with the `key` of the page) or a screen of the app (`kind` "chat", the list of the
   chats). A layout has at most MAX_TABS tabs, in any order, and Chat is a tab like each other: anywhere, with another
   name, or not there. An entry without a `kind` is a page, and a list where no entry has a `kind` (a file of before
   2026-12-13) has Chat last, so no space loses Chat. The top-level `tabs` are the page tabs of the default layout, for
   an app of before the layouts; the service writes them with each change, and keeps the `tabs` of before the first
   layouts as `tabsBefore`, for the reset.

   A space file without `layouts` (each space of before 2026-12-13) gives two: "Default", with the tabs that the space
   had, and "One bar". A member whose own file has `oneBar` true from before, and no `layout`, is on "One bar" while the
   space has a layout with that ID. The own `tabs` of a member from before are read by nothing and stay in the file.

2. Four switches for the parts of the app that the space uses, for the whole space, in one plain file of the service,
   `<data>/spaces/<space ID>/settings.json`. A space without the file has each on:

       {"features": {"ai_spend": true, "group_chats": true, "chat_costs": true, "release_log": true}}

   The service answers a phone of a space with a switch off as a Mac from before that part does, so an app of any age
   shows none of it:
   - `ai_spend`: the AI spend on the Finance tab of the phone. Off, the route of the spend answers a phone 404.
     `coconuts spend` still answers.
   - `group_chats`: the group chats of the phone members. Off, the room view of a phone has no `groups` and no
     `group_people`, so the app lists no group chat and offers no new one, and the service refuses a new one from a
     phone. The group chats that exist stay on the Mac and show again when the switch is on. `coconuts chat` still
     lists them, and `coconuts chat create` still makes one.
   - `chat_costs`: the app shows what a reply and a chat cost. Off, the usage route of a chat answers a phone 404.
   - `release_log`: the log of releases on the Product page. The agent of the space writes that page, so the service
     gates no route for it: the agent reads the switch (`coconuts company settings --json`) and, off, writes the page
     without the log (`skills/coconut/references/product-page.md`).

3. Its projects, in the same file: each a part of the space for one business or product of it (the owner,
   2026-12-11: "There are projects now"), with an ID and a name, in the order that the company gives:

       {"projects": [{"id": "store", "name": "Store"}, {"id": "app", "name": "App"}]}

   A project has its own folder, `projects/<ID>` in the folder of the space (the folder of its starter agent, as for
   the layouts), which the service makes when it keeps the project and again before each turn of a chat in it. A new
   chat of a phone may start in a project (`project` of its first message, team_phones.py), or in none: the choice is
   optional. The agent gets the name and the folder of the project in the rules of each turn of that chat
   (team_turns.py). A space without the field has no project, and the app offers no choice. A project that the list
   no longer has leaves its folder and its chats as they are: the chats are in no project from then on.

No name of a company is here.

Routes:
- `GET /v1/team/rooms/<space>/settings` for a tool of this Mac (`coconuts company settings`, the token of the bridge file)
  and for the phone of a member of the space: `{"room", "settings": {"layouts", "default", "features"}, "defaults"}`.
- `PUT /v1/team/rooms/<space>/settings` for a tool of this Mac only, with one or more of `layouts` (the whole list, in
  its order: a layout that the list lacks goes), `default` (the ID of a layout), `features` (a switch that the body
  does not name stays) and `projects` (the whole list, in its order). A value that is not valid answers 400 and changes nothing.
- `DELETE /v1/team/rooms/<space>/settings` for a tool of this Mac only: the switches are on again, the space has no
  project (the folders of the projects stay), and the space file loses `layouts` and `default`, so the space has the
  two layouts of a space without them: "One bar", and "Default" with the tabs that the space had before its first
  layouts. The first write of layouts keeps those tabs as `tabsBefore` of the space file, and the reset puts them
  back. A space whose layouts were set before 2026-12-14 has no such copy: its "Default" then has the page tabs of
  its last default layout, with Chat last. The reset removes no page, no chat and no choice of a member: a member
  whose layout is gone is on the default.
- `GET /v1/arrangement` of a phone (TeamPhoneFiles._phone_layout) answers `space` as `{"layouts", "default", "layout",
  "by", "tabs"}`: `layout` is the ID of the layout of the member and `by` says why, "choice", "default", "company"
  (the operator placed the member on it, member_prefs.py) or "one_bar" (the own `oneBar` of before). `tabs` are the page tabs of that layout, for an app of before the layouts.
- `PUT /v1/arrangement` of a phone takes `layout`, the ID of a layout of the space, and refuses a change of the own
  `tabs` or `oneBar` (403): the company sets what its people see (the owner, 2026-12-13).

A settings file that a person edited by hand reads with care: a field that is not valid has its default, an unknown
field does nothing, and a file that is no JSON object is DEFAULTS, with `error` in the answer. The space file reads the
same way: a layout or a tab that is not valid is not there, and `layouts` with no valid layout counts as none.
"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from pathlib import Path
from secrets import token_hex

from .service_base import ServiceError

NAME = 'settings.json'
LIMIT = 16 * 1024
DEFAULTS = {'features': {'ai_spend': True, 'group_chats': True, 'chat_costs': True, 'release_log': True}, 'projects': []}
SPACE_ID = re.compile(r'[a-f0-9]{64}')
NO_SPACE = 'This Mac is in no company with this ID.'
SPEND_OFF = 'The AI spend is off in this company.'
COSTS_OFF = 'The costs of a chat are off in this company.'
GROUPS_OFF = 'Group chats are off in this company. The operator of the Mac turns them on with coconuts company settings.'
# One writer at a time: a change reads the file and writes it whole.
_LOCK = threading.Lock()


MAX_LAYOUTS = 12
MAX_PROJECTS = 20
PROJECTS = 'projects'
# A tab is a route of the app, and the app has this many (exact/app.contract, `routes nav`).
MAX_TABS = 12
MAX_NAME = 40
LAYOUT_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,31}')
PAGE_KEY = re.compile(r'[a-z0-9][a-z0-9-]{0,63}')
SYMBOL = re.compile(r'[A-Za-z0-9._-]{0,64}')
CHAT = {'kind': 'chat', 'name': 'Chat', 'symbol': ''}
# The field of the space file with the `tabs` that the company had before its first layouts, for the reset.
BEFORE = 'tabsBefore'
ONE_BAR = {'id': 'one-bar', 'name': 'One bar', 'oneBar': True, 'tabs': []}
TABS_FIXED = ('The company sets the tabs. Choose one of the layouts of the company in Settings. The operator of the Mac '
              'changes a layout with coconuts company settings.')
NO_PROJECT_FOLDER = ('This company has no folder of its own for the folders of its projects: its agent is shared with '
                     'another company. Give the company an agent of its own first (coconuts agent new).')
NO_FOLDER = ('This company has no folder of its own for its layouts: its agent is shared with another company. Give the '
             'company an agent of its own first (coconuts agent new).')


def _name(value) -> str | None:
    """A name on one line of 1 to MAX_NAME characters, or None."""
    text = ' '.join(value.split()) if isinstance(value, str) else ''
    return text if 0 < len(text) <= MAX_NAME and text.isprintable() else None


def _tab(value) -> dict | None:
    """One tab as the app reads it, or None for an entry that is no tab."""
    if not isinstance(value, dict) or value.get('kind', 'page') not in ('page', 'chat'):
        return None
    kind, symbol = value.get('kind', 'page'), value.get('symbol', '')
    name = _name(value.get('name')) or (CHAT['name'] if kind == 'chat' and 'name' not in value else None)
    if name is None or not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
        return None
    if kind == 'chat':
        return {'kind': 'chat', 'name': name, 'symbol': symbol} if 'key' not in value else None
    key = value.get('key')
    return {'kind': 'page', 'name': name, 'symbol': symbol, 'key': key} \
        if isinstance(key, str) and PAGE_KEY.fullmatch(key) else None


def tabs_of(value) -> list[dict]:
    """The tabs of a list of a file: each valid entry once, at most MAX_TABS. A list where no entry has a `kind` is of
    before 2026-12-13, when Chat was always the last tab: it gets Chat last."""
    entries = value if isinstance(value, list) else []
    tabs, seen = [], set()
    for tab in map(_tab, entries):
        mark = tab and (tab.get('key') or 'kind:chat')
        if tab and mark not in seen:
            seen.add(mark)
            tabs.append(tab)
    if not any(isinstance(entry, dict) and 'kind' in entry for entry in entries):
        tabs = tabs[:MAX_TABS - 1] + [dict(CHAT)]
    return tabs[:MAX_TABS]


def layouts_of(file, tabs) -> dict:
    """The layouts of a space and the ID of its default: those of the space file `file`, or for a file without them
    "Default" with `tabs` (the tabs that the space had before the layouts) and "One bar"."""
    found, seen = [], set()
    for item in file.get('layouts') if isinstance(file, dict) and isinstance(file.get('layouts'), list) else ():
        ident = item.get('id') if isinstance(item, dict) else None
        if not isinstance(ident, str) or not LAYOUT_ID.fullmatch(ident) or ident in seen or len(found) == MAX_LAYOUTS:
            continue
        one_bar = item.get('oneBar') is True
        own = [] if one_bar and not item.get('tabs') else tabs_of(item.get('tabs'))
        seen.add(ident)
        found.append({'id': ident, 'name': _name(item.get('name')) or ident, 'oneBar': one_bar, 'tabs': own})
    if not found:
        return {'layouts': [{'id': 'default', 'name': 'Default', 'oneBar': False, 'tabs': tabs_of(tabs)},
                            copy.deepcopy(ONE_BAR)], 'default': 'default', 'configured': False}
    default = file.get('default')
    return {'layouts': found, 'default': default if default in seen else found[0]['id'], 'configured': True}


def member_layout(config: dict, arrangement) -> tuple[str, str]:
    """The ID of the layout of a member with the own file `arrangement`, and why: "choice" (the `layout` of the file
    names a layout of the space), "company" (it does, and `placed` of the file names the same layout: the operator
    put the member on it, member_prefs.member_place, and the member chose no other since), "one_bar" (the file has
    the one bar of before the layouts, and the space has a layout "one-bar" with the one bar) or "default". A layout
    that the space removed is no choice."""
    own = arrangement if isinstance(arrangement, dict) else {}
    layouts = {layout['id']: layout for layout in config['layouts']}
    if isinstance(own.get('layout'), str) and own['layout'] in layouts:
        return own['layout'], 'company' if own.get('placed') == own['layout'] else 'choice'
    if 'layout' not in own and own.get('oneBar') is True and own.get('version') == 2 \
            and layouts.get(ONE_BAR['id'], {}).get('oneBar'):
        return ONE_BAR['id'], 'one_bar'
    return config['default'], 'default'


def checked_layouts(value) -> list[dict]:
    """The `layouts` of a PUT as the file keeps them, or 400."""
    def refuse(text: str):
        raise ServiceError(400, text)
    if not isinstance(value, list) or not 0 < len(value) <= MAX_LAYOUTS:
        refuse(f'layouts is a list of 1 to {MAX_LAYOUTS} layouts.')
    found, seen = [], set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {'id', 'name', 'oneBar', 'tabs'}:
            refuse('A layout has an id, a name, oneBar and tabs.')
        ident = item.get('id')
        if not isinstance(ident, str) or not LAYOUT_ID.fullmatch(ident) or ident in seen:
            refuse('The id of a layout is 1 to 32 lower-case letters, digits and hyphens, and no two layouts share '
                   'one.')
        name = _name(item.get('name', ident)) or refuse(f'The name of a layout is 1 to {MAX_NAME} characters.')
        if not isinstance(item.get('oneBar', False), bool):
            refuse('oneBar is true or false.')
        entries = item.get('tabs', [])
        if not isinstance(entries, list) or len(entries) > MAX_TABS:
            refuse(f'tabs is a list of at most {MAX_TABS} tabs.')
        tabs = []
        for entry in entries:
            tab = _tab(entry) if isinstance(entry, dict) and not set(entry) - {'kind', 'name', 'symbol', 'key'} else None
            if tab is None:
                refuse('A tab is {"kind": "page", "name", "symbol", "key"} with the key of a page, or {"kind": "chat", '
                       f'"name", "symbol"}}. A name is 1 to {MAX_NAME} characters, and a symbol is the name of an SF '
                       'Symbol or empty.')
            if any(other.get('key') == tab.get('key') and other['kind'] == tab['kind'] for other in tabs):
                refuse('A layout shows a page once, and Chat once.')
            tabs.append(tab)
        one_bar = item.get('oneBar', False)
        if not one_bar and not tabs:
            refuse(f'The layout {ident} has no tab. Give it a tab, or oneBar true for the one bar.')
        seen.add(ident)
        found.append({'id': ident, 'name': name, 'oneBar': one_bar, 'tabs': tabs})
    return found


def _project(value) -> dict | None:
    """One project as the file keeps it, or None."""
    if not isinstance(value, dict) or set(value) - {'id', 'name'}:
        return None
    ident, name = value.get('id'), _name(value.get('name'))
    return {'id': ident, 'name': name} if isinstance(ident, str) and LAYOUT_ID.fullmatch(ident) and name else None


def projects_of(value) -> list[dict]:
    """The projects of a file: each valid one, the first of an ID, at most MAX_PROJECTS."""
    found, seen = [], set()
    for project in map(_project, value if isinstance(value, list) else []):
        if project and project['id'] not in seen:
            seen.add(project['id'])
            found.append(project)
    return found[:MAX_PROJECTS]


def checked_projects(value) -> list[dict]:
    """The `projects` of a PUT as the file keeps them, or 400. An empty list is a space with no project."""
    if not isinstance(value, list) or len(value) > MAX_PROJECTS:
        raise ServiceError(400, f'projects is a list of at most {MAX_PROJECTS} projects.')
    found = projects_of(value)
    if len(found) != len(value):
        raise ServiceError(400, 'A project is {"id", "name"}: the id is 1 to 32 lower-case letters, digits and hyphens, '
                                f'no two projects share one, and the name is 1 to {MAX_NAME} characters.')
    return found


def resolved(value) -> dict:
    """The settings that a file with `value` gives: each valid switch and project of it, and the default of each
    other."""
    settings = copy.deepcopy(DEFAULTS)
    features = value.get('features') if isinstance(value, dict) else None
    for key in settings['features']:
        if isinstance(features, dict) and isinstance(features.get(key), bool):
            settings['features'][key] = features[key]
    settings[PROJECTS] = projects_of(value.get(PROJECTS) if isinstance(value, dict) else None)
    return settings


def changed(settings: dict, features) -> dict:
    """`settings` with the `features` of a PUT, or 400 for a change that is not valid."""
    if not isinstance(features, dict) or not features:
        raise ServiceError(400, 'features is an object of switches.')
    settings = copy.deepcopy(settings)
    for key, value in features.items():
        if key not in settings['features'] or not isinstance(value, bool):
            raise ServiceError(400, f'A feature is one of {", ".join(settings["features"])}, and it is true or false.')
        settings['features'][key] = value
    return settings


class SpaceSettings:
    """The settings routes of Service, and what a switch that is off takes from the routes of a phone."""

    def _space_settings_path(self, space: str) -> Path:
        if not isinstance(space, str) or not SPACE_ID.fullmatch(space):
            raise ServiceError(404, NO_SPACE)
        return Path(self.root) / 'spaces' / space / NAME

    def _space_settings_read(self, space: str) -> tuple[dict, str | None]:
        """The settings of a space and, for a file that does not read, why. A link is no file of the service."""
        path = self._space_settings_path(space)
        try:
            if path.is_symlink() or path.parent.is_symlink() or path.parent.parent.is_symlink():
                raise ValueError(NAME)
            with open(path, 'rb') as stream:
                content = stream.read(LIMIT + 1)
            if len(content) > LIMIT:
                raise ValueError(NAME)
            value = json.loads(content.decode('utf-8'))
            if not isinstance(value, dict):
                raise ValueError(NAME)
        except FileNotFoundError:
            return resolved(None), None
        except (OSError, ValueError, RecursionError):
            return resolved(None), f'{NAME} is not a JSON object. The company has the default settings.'
        return resolved(value), None

    def space_layouts(self, space: str) -> dict:
        """The layouts of a space, the ID of its default, and `configured`: whether the space file has layouts."""
        from .arrangement import NAME as LAYOUT, read
        with self.lock:
            row = self.team_store.room(space)
            found = self._space_layout_folder(space, row) if row else None
        file = read(found[1] / LAYOUT)['arrangement'] if found else None
        if isinstance(file, dict) and isinstance(file.get('layouts'), list):
            config = layouts_of(file, None)
            if config['configured']:
                return config
        return layouts_of(None, (self._phone_space_layout(space) or {}).get('tabs'))

    def _space_layouts_write(self, space: str, layouts: list[dict] | None, default: str | None) -> None:
        """Write `layouts` and `default` into the space file, with the page tabs of the default layout as `tabs` for an
        app of before the layouts, and keep each other field of the file. None removes the two fields."""
        from .arrangement import LIMIT as LAYOUT_LIMIT, NAME as LAYOUT, read
        with self.lock:
            row = self.team_store.room(space)
            found = self._space_layout_folder(space, row) if row else None
        if found is None:
            if layouts is None:
                return
            raise ServiceError(409, NO_FOLDER)
        path = found[1] / LAYOUT
        if path.is_symlink() or found[1].is_symlink():
            raise ServiceError(409, f'{LAYOUT} of the company is a symbolic link. Coconuts writes no file there.')
        answer = read(path)
        if 'error' in answer or (answer['arrangement'] is None and os.path.lexists(path)):
            raise ServiceError(409, f'{LAYOUT} of the company is not a JSON object. Repair or remove {path} first.')
        file = dict(answer['arrangement'] or {})
        if layouts is None:
            if 'layouts' not in file and 'default' not in file:
                return
            file.pop('layouts', None)
            file.pop('default', None)
            if BEFORE in file:
                # The tabs that the company had before its first layouts come back: null is a file without tabs.
                before = file.pop(BEFORE)
                file.pop('tabs', None)
                if before is not None:
                    file['tabs'] = before
        else:
            if not layouts_of(file, None)['configured']:
                # The first layouts of the company: each write below replaces `tabs`, so the reset needs this copy.
                file[BEFORE] = file.get('tabs')
            first = next(layout for layout in layouts if layout['id'] == default)
            file.update(layouts=layouts, default=default,
                        tabs=[{k: tab[k] for k in ('name', 'symbol', 'key')} for tab in first['tabs']
                              if tab['kind'] == 'page'])
        text = (json.dumps(file, indent=2, ensure_ascii=False) + '\n').encode()
        if len(text) > LAYOUT_LIMIT:
            raise ServiceError(400, f'{LAYOUT} of the company is at most {LAYOUT_LIMIT // 1024} KB.')
        found[1].mkdir(mode=0o700, parents=True, exist_ok=True)
        part = path.with_name(f'.{token_hex(16)}.part')
        handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(handle, 'wb') as stream:
                stream.write(text)
            os.replace(part, path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    def space_settings(self, space: str) -> dict:
        """The settings of a space as each route answers them."""
        settings, error = self._space_settings_read(space)
        config = self.space_layouts(space)
        answer = {'room': space, 'settings': {'layouts': config['layouts'], 'default': config['default'], **settings},
                  'defaults': copy.deepcopy(DEFAULTS), 'configured': config['configured']}
        if error:
            answer['error'] = error
        return answer

    def space_feature(self, space: str, feature: str) -> bool:
        """True when the space has the feature on. A space with no file, and a file that does not read, has each."""
        try:
            return self._space_settings_read(space)[0]['features'].get(feature, True)
        except ServiceError:
            return True

    def space_projects(self, space: str) -> list[dict]:
        """The projects of a space, in their order. A file that does not read has none."""
        try:
            return self._space_settings_read(space)[0][PROJECTS]
        except ServiceError:
            return []

    def space_project_folder(self, space: str, project: str) -> Path | None:
        """The folder of a project of the space, `projects/<ID>` in the folder of the space, made (0700) when it is
        not there. None for a space with no folder of its own, or a folder that is a link or no folder."""
        with self.lock:
            row = self.team_store.room(space)
            found = self._space_layout_folder(space, row) if row else None
        if found is None or not LAYOUT_ID.fullmatch(project):
            return None
        folder = found[1] / PROJECTS / project
        try:
            for part in (found[1] / PROJECTS, folder):
                part.mkdir(mode=0o700, parents=True, exist_ok=True)
                if part.is_symlink() or not part.is_dir():
                    return None
        except OSError:
            return None
        return folder

    def _space_settings_write(self, space: str, settings: dict | None) -> None:
        """Write the file whole (0600) in its folders (0700), or remove it for None. A space with no project keeps no
        `projects` in the file."""
        path = self._space_settings_path(space)
        if settings is None:
            path.unlink(missing_ok=True)
            return
        if not settings.get(PROJECTS):
            settings = {key: value for key, value in settings.items() if key != PROJECTS}
        for folder in (path.parent.parent, path.parent):
            folder.mkdir(mode=0o700, exist_ok=True)
            if folder.is_symlink() or not folder.is_dir():
                raise ServiceError(409, 'The folder of the settings is a symbolic link or no folder.')
        part = path.with_name(f'.{token_hex(16)}.part')
        handle = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(handle, 'wb') as stream:
                stream.write((json.dumps(settings, indent=2, ensure_ascii=False) + '\n').encode())
            os.replace(part, path)
        except BaseException:
            part.unlink(missing_ok=True)
            raise

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        parts = path.strip('/').split('/')[2:]
        if len(parts) != 3 or parts[0] != 'rooms' or parts[2] != 'settings' or method not in ('GET', 'PUT', 'DELETE'):
            return super()._team_route(method, path, data)
        space = parts[1]
        with self.lock:
            if self.team_store.room(space) is None:
                raise ServiceError(404, NO_SPACE)
        with _LOCK:
            if method == 'PUT':
                if not isinstance(data, dict) or not data or set(data) - {'layouts', 'default', 'features', PROJECTS}:
                    raise ServiceError(400, 'Send layouts, default, features or projects.')
                # Each part is checked before the first write, so a refusal changes nothing.
                settings = changed(self._space_settings_read(space)[0], data['features']) if 'features' in data else None
                if PROJECTS in data:
                    projects = checked_projects(data[PROJECTS])
                    with self.lock:
                        row = self.team_store.room(space)
                        if projects and (row is None or self._space_layout_folder(space, row) is None):
                            raise ServiceError(409, NO_PROJECT_FOLDER)
                    settings = dict(settings or self._space_settings_read(space)[0], projects=projects)
                if 'layouts' in data or 'default' in data:
                    config = self.space_layouts(space)
                    layouts = checked_layouts(data['layouts']) if 'layouts' in data else config['layouts']
                    ids = [layout['id'] for layout in layouts]
                    default = data.get('default', config['default'] if config['default'] in ids else ids[0])
                    if default not in ids:
                        raise ServiceError(400, f'default is the id of a layout of the company: {", ".join(ids)}.')
                    self._space_layouts_write(space, layouts, default)
                if settings is not None:
                    self._space_settings_write(space, settings)
                    for project in settings.get(PROJECTS, []):
                        self.space_project_folder(space, project['id'])
            elif method == 'DELETE':
                self._space_layouts_write(space, None, None)
                self._space_settings_write(space, None)
            answer = self.space_settings(space)
        if method != 'GET':
            # Each phone of the space reads its room view and its layout again.
            self._phones_tell(room=space)
        return answer

    def _phone_layout(self, member: str, method: str, data: dict, repeat: str, room: str | None = None) -> dict:
        """The layout of a member (TeamPhoneFiles._phone_layout) under the layouts of the space: a GET answers them
        with the layout of the member, and a PUT takes a choice of one of them and no own tabs."""
        if room is None:
            return super()._phone_layout(member, method, data, repeat, room)
        config = self.space_layouts(room)
        layouts = {layout['id']: layout for layout in config['layouts']}
        if method == 'GET':
            answer = super()._phone_layout(member, method, data, repeat, room)
            ident, by = member_layout(config, answer.get('arrangement'))
            answer['space'] = {'layouts': config['layouts'], 'default': config['default'], 'layout': ident, 'by': by,
                               'tabs': [{k: tab[k] for k in ('name', 'symbol', 'key')}
                                        for tab in layouts[ident]['tabs'] if tab['kind'] == 'page']}
            return answer
        value = data.get('arrangement') if isinstance(data, dict) else None
        if isinstance(value, dict):
            stored = super()._phone_layout(member, 'GET', {}, '').get('arrangement') or {}
            # The file of a member of before the layouts can hold own tabs and the one bar: they stay as they are.
            if any(value.get(field, ...) != stored.get(field, ...) for field in ('tabs', 'oneBar')):
                raise ServiceError(403, TABS_FIXED)
            if 'layout' in value and value['layout'] not in layouts:
                raise ServiceError(400, f'This company has no such layout. Its layouts: {", ".join(layouts)}.')
        return super()._phone_layout(member, method, data, repeat, room)

    def _phone_space(self, space: dict, member: str) -> dict:
        view = super()._phone_space(space, member)
        if not self.space_feature(space['room'], 'group_chats'):
            # As a Mac from before the group chats: an app that reads neither field shows no group chat.
            view.pop('groups', None)
            view.pop('group_people', None)
        return view

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        parts = path.strip('/').split('/')
        space = place[0]
        if len(parts) >= 5 and parts[:3] == ['v1', 'team', 'rooms'] and parts[3] == space:
            if parts[4:] == ['settings'] and method == 'GET':
                return self.space_settings(space)
            if parts[4:] == ['spend'] and method == 'GET' and not self.space_feature(space, 'ai_spend'):
                raise ServiceError(404, SPEND_OFF)
            if parts[4:] == ['groups'] and method == 'POST' and not self.space_feature(space, 'group_chats'):
                raise ServiceError(409, GROUPS_OFF)
            if len(parts) == 7 and parts[6] == 'usage' and method == 'GET' and parts[4] in ('directs', 'groups') \
                    and not self.space_feature(space, 'chat_costs'):
                raise ServiceError(404, COSTS_OFF)
        return super().phone_request(method, path, data, place, repeat)
