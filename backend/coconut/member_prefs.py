"""What each phone member of a space chose, so the company knows what its people see.

Each choice of a member is a file of the service, in the folder of the member, and the phone keeps only a copy:
`layout.json` (which layout of the space the member uses, the text size, the colors of chats, the pins) and
`notifications.json` (the pause and the level for the agents). This module reads them for the operator of the Mac, and
lets the operator place a member on a layout of the company. It answers no message, no title of a chat and no content
of a page: only preferences.

Route, for a tool of this Mac (`coconuts member prefs`, the token of the bridge file) and for the phone of each member
of the space (the owner, 2026-12-13: each member can know what the others see):

- `GET /v1/team/rooms/<space>/prefs`: `{"room", "default", "layouts", "members"}`. `layouts` are the layouts of the
  space (space_settings.py), each `{"id", "name", "oneBar", "tabs"}`, and `default` the ID of the default. `members` are
  the phone members by name, each:

      {"member": "<ID>", "name": "Ann",
       "layout": {"id": "desk", "name": "Support desk", "by": "choice"},
       "text": {"value": "bigger", "by": "choice"},
       "colors": 2, "pins": ["plan"],
       "notifications": {"paused_until": null, "agents": "all", "by": "default"},
       "unread": ["tabs"]}

  `by` says where a value comes from: "choice" (the member's own file has it), "default" (the member chose none, so
  the default of the space or of the app counts) or, for the layout only, "company" (the operator of the Mac placed
  the member on it with the PUT below, and the member chose no other since) and "one_bar" (the one bar that the
  member turned on before the layouts of 2026-12-13). `colors` is how many chats the member gave a color: the IDs of the
  chats stay out. `unread` names the fields of the own file from before the layouts that nothing reads now (`tabs`,
  `oneBar`): they stay in the file so that a person can look at them.
  With `?member=<member ID or name>`, only that member; a value that is not one phone member of the space answers 409.
- `PUT /v1/team/rooms/<space>/prefs` for a tool of this Mac only (`coconuts member layout`), with `{"member",
  "layout"}`: the operator places one member on a layout of the company (its ID), or with null back on the default
  of the company. The company sets what its people see, so it can place a person; the member can still choose another
  layout afterwards. The answer is that of the GET for that member.

A phone reads only the members of its own space (the route of another space answers it 403), and of each member
only `member`, `name`, `layout`, `text` and `pins`: what the member sees. A view of the member shows the pins too
(view_as.py), so the list hides nothing by leaving them out; for a phone `pins` are the keys that pin a page, as
the view has them, and for the operator each key of the file. The notifications are the member's own quiet hours and
decide nothing that another member needs, so only the operator reads them (the owner's call, 2026-12-14); the colors
of chats stay with the operator too.

An app from before `by: "company"` (2026-12-14) words a member whom the operator placed as "from before the layouts"
until it takes its update. A phone sends no version and names nothing that it knows on this route, so the service
cannot tell such an app from a new one, and the answer keeps `company` for each of them.
"""
from __future__ import annotations

from .service_base import ServiceError
from .space_settings import NO_SPACE, member_layout

OTHER_SPACE = 'This phone is not in this company.'

# What the phone of a member reads of each member of its company.
PHONE_READS = ('member', 'name', 'layout', 'text', 'pins')

TEXT = ('smaller', 'normal', 'bigger', 'biggest')
COLORS = ('yellow', 'green', 'teal', 'blue')


def prefs_of(config: dict, own, notifications: dict, notified: bool) -> dict:
    """The preferences of one member from the own layout file `own` (an object or None) and the notification
    settings, under the layouts `config` of the space."""
    own = own if isinstance(own, dict) else {}
    ident, by = member_layout(config, own)
    name = next(layout['name'] for layout in config['layouts'] if layout['id'] == ident)
    text = own.get('text') if own.get('text') in TEXT else None
    colors = own.get('colors') if isinstance(own.get('colors'), dict) else {}
    pins = own.get('pins') if isinstance(own.get('pins'), list) else []
    return {
        'layout': {'id': ident, 'name': name, 'by': by},
        'text': {'value': text or 'normal', 'by': 'choice' if text else 'default'},
        'colors': sum(1 for color in colors.values() if color in COLORS),
        'pins': [pin for pin in pins if isinstance(pin, str)][:20],
        'notifications': dict(notifications, by='choice' if notified else 'default'),
        # What the file holds from before the layouts. A one bar that still decides the layout is not unread.
        'unread': [field for field in ('tabs', 'oneBar')
                   if field in own and not (field == 'oneBar' and by == 'one_bar')],
    }


class MemberPrefs:
    """The route of the preferences of the members. Service mixes this class in before SpaceSettings."""

    def member_prefs(self, space: str, member: str) -> dict:
        """The preferences of one phone member of the space."""
        from .arrangement import read
        from .team_phone_push import SETTINGS, SETTINGS_FILE
        own = self._phone_layout(member, 'GET', {}, '').get('arrangement')
        path = self.root / 'members' / member / SETTINGS_FILE
        notified = not any(folder.is_symlink() for folder in self._phone_member_folders(path)) \
            and read(path)['arrangement'] is not None
        settings = self._push_settings(member)
        return prefs_of(self.space_layouts(space), own, {name: settings[name] for name in SETTINGS}, notified)

    def member_place(self, space: str, member: str, layout) -> None:
        """Put a member on a layout of the company, or with None back on its default: `layout` of the member's own
        `layout.json`, with `placed`, the same ID, which says that the company set it (space_settings.member_layout).
        Each other field of the file stays. The member can choose another layout afterwards."""
        from .arrangement import NAME, checked
        ids = [found['id'] for found in self.space_layouts(space)['layouts']]
        if layout is not None and layout not in ids:
            raise ServiceError(400, f'This company has no such layout. Its layouts: {", ".join(ids)}. Nothing changed.')
        with self.lock:
            current = self._phone_layout(member, 'GET', {}, '')
            if 'error' in current:
                raise ServiceError(409, f'{NAME} of this member is not a JSON object. Repair or remove it first. '
                                        'Nothing changed.')
            own = dict(current['arrangement'] or {})
            for field in ('layout', 'placed'):
                own.pop(field, None)
            if layout is not None:
                own.update(layout=layout, placed=layout)
            self._phone_member_write(self.root / 'members' / member / NAME, checked({'arrangement': own})[1].encode())
        # The phones of the member read the layout again.
        self._phones_tell(member)

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        parts = path.strip('/').split('/')[2:]
        if not self.team_phones or len(parts) != 3 or parts[0] != 'rooms' or parts[2] != 'prefs' \
                or method not in ('GET', 'PUT'):
            return super()._team_route(method, path, data)
        space = parts[1]
        with self.lock:
            if self.team_store.room(space) is None:
                raise ServiceError(404, NO_SPACE)
            people = sorted(self._team_phone_members(space), key=lambda row: (row['name'].lower(), row['member']))
        if method == 'PUT' and (set(data) != {'member', 'layout'} or not isinstance(data['member'], str)
                                or not isinstance(data['layout'], (str, type(None)))):
            raise ServiceError(400, 'Send member and layout: the ID of a layout of the company, or null for its default.')
        wanted = data.get('member')
        if wanted is not None:
            people = [row for row in people if isinstance(wanted, str) and wanted.strip() in (row['member'], row['name'])]
            if len(people) != 1:
                raise ServiceError(409, f'{wanted!r} is not one phone member of this company. Give a member ID of '
                                        'coconuts member prefs.')
        if method == 'PUT':
            self.member_place(space, people[0]['member'], data['layout'])
        config = self.space_layouts(space)
        return {'room': space, 'default': config['default'], 'layouts': config['layouts'],
                'members': [dict(member=row['member'], name=row['name'], **self.member_prefs(space, row['member']))
                            for row in people]}

    def phone_request(self, method: str, path: str, data: dict, place: tuple[str, str], repeat: str = '') -> dict:
        parts = path.strip('/').split('/')
        if method != 'GET' or len(parts) != 5 or parts[:3] != ['v1', 'team', 'rooms'] or parts[4] != 'prefs':
            return super().phone_request(method, path, data, place, repeat)
        # The space of the phone decides what it reads.
        if parts[3] != place[0]:
            raise ServiceError(403, OTHER_SPACE)
        answer = self._team_route('GET', f'/v1/team/rooms/{place[0]}/prefs', {})
        # A member reads what the others see: not how they are notified, which only the operator reads. The pins are
        # those that pin a page, as a view of the member has them: each member of a company sees the same pages, and a
        # key of a page that is gone or hidden pins nothing (team_phone_pages.py).
        from .team_phone_pages import pins_of
        shown = {page['key'] for page in self._phone_library(place[0], place[1])['documents']}
        return dict(answer, members=[dict({key: row[key] for key in PHONE_READS},
                                          pins=[key for key in pins_of(row) if key in shown])
                                     for row in answer['members']])
