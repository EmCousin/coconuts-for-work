"""The one service of Coconuts on a Mac: the spaces of the Mac and the harness agents that they share (docs/team-log.md, "Mac").

`python3 -m coconut` runs this service object in server.py. This service does four things:

1. It keeps the spaces of this Mac in step with the relay: the store, the sync thread, the socket watcher and the
   helper of team.py.
2. It serves the space routes on the main listener with the token of <data>/gateway/bridge.json, so `coconuts company` and
   scripts/team.py work against it.
3. It keeps the agents that this Mac declares for the space, and it saves their pages for the space.
4. It gives the messages of the team chat that name an agent with its chat connected to the agent runner of that agent,
   and writes the replies into the chat (team_turns.py). The `coconut` adapter of the harness takes the turns with
   the routes poll, events and messages of the bridge (gateway_bridge.py).

It imports no harness module. It reads and changes no file
under an agent folder, starts no harness, copies no key, runs no scheduler, worker or kanban adapter,
opens no tunnel listener, pairs no phone and sends no push notification. Its only child process is the team helper.
The runner of Coconuts is an exception: unless the setting `harness` says `off` (runner/__init__.py), server.main
starts one more child, the runner, which runs the harness. The service still imports no harness module, and the runner
is one more adapter of the bridge. It takes no turn of a home with an outside adapter (gateway_bridge.Homes).
The setting `team-phones` (team_phones.SETTING) is the exception: with it, the service pairs the phone of a member of
a space, serves it on the tunnel listener (team_phones.py) and notifies it (team_phone_push.py).
Only the operator's command `coconuts agent connect-chat` sets `chat` on the record of an agent
(scripts/team_chat.py), in a process of its own. It changes no file in the agent folder.
The one exception is the setting `pages_in_files` (page_files.py): with it, the pages of an agent are files in
`<home>/pages/`.

An agent of this Mac is a record that the person declares (`POST /v1/team/bots`): a name, an avatar and a color with the
rules of a `member` entry, and the agent folder that the agent stands for. The service stores the path of the home and
compares it. It never opens it. A page (`POST /v1/gateway/document`) names the home, so the home names the agent. No
person reads the Library on this Mac, so each page names the audience "team". A page of an agent that no space has yet
waits on this Mac, and the sync writes it when the agent is shared. The tooling deletes a page with
`DELETE /v1/gateway/document` and `{home, key}`, without an audience.

Routes, each with the token of the bridge file:

- `GET /v1/team/status`: the mode, the version of the code, whether the helper is there, the count of the agents and of
  the agents that answer in their direct chats, and the spaces in short form.
- `GET /v1/team/bots`, `POST /v1/team/bots` with `{name, avatar, color, home}`,
  `PATCH /v1/team/bots/<bot>` with `{name, avatar, color, chat, plugin}`, `DELETE /v1/team/bots/<bot>`. `plugin` is
  the mark of an earlier version, which `coconuts agent disconnect-chat` sets to false. Each agent in `GET`
  also has `adapter`: whether the adapter of its agent runner polls now.

`chat` says that the agent answers in the team chat. A declared agent starts with false. The step that connects the agent
to its harness agent sets it to true. While it is true, the `bot` entry of the agent has `open: true`, so the app offers
the agent after `@`. A change of `chat` writes the entry again in each space of the agent at the next pass.
- `GET`, `PUT` and `DELETE /v1/team/rooms/<space>/settings` for `coconuts company settings` (space_settings.py).
- `GET /v1/team/rooms/<space>/prefs` for `coconuts member prefs` (member_prefs.py).
- `GET /v1/team/rooms/<space>/view-as` for `coconuts member views` (view_as.py).
- The routes of team.py, `POST /v1/gateway/document` and `DELETE /v1/gateway/document`.
- `POST /v1/agents/<name or ID>/usage` for `coconuts usage record` (usage.record_outside_run), and
  `GET /v1/agents/usage` for `coconuts spend` (usage.usage_summary), with `GET /v1/agents/spend` for
  `coconuts spend --range` (spend.spend_report). Coconuts opens no agent folder here, so the
  spend of an agent is its rows of the usage record. `GET /v1/agents` stays refused: the agents of this Mac are in
  `GET /v1/team/bots`.
- `POST /v1/gateway/poll`, `/v1/gateway/events`, `/v1/gateway/messages` and `/v1/gateway/files` for the team adapter.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import threading

from .documents import SCHEMA as DOCUMENTS_SCHEMA, Documents
from .gateway_bridge import GatewayBridge
from .runner import setting as runner_setting
from .page_files import FilePages, scan, taken
from .service_base import (MODE_MARK, TEAM_MODE, ServiceError, check_data_folder, encoded, now, open_store,
                           release_data_folder, take_data_folder, uid)
from .service_restart import ServiceRestart
from .team import SCHEMA as TEAM_SCHEMA, Team, member_profile
from .team_store import ACTIVE, BOT_DIRECTS_EVENT, unicode_text
from .team_groups import TeamGroups
from .member_prefs import MemberPrefs
from .view_as import ViewAs
from .team_phone_files import TeamPhoneFiles
from .team_phone_pages import TeamPhonePages
from .team_phone_people import TeamPhonePeople
from .team_phone_github import TeamPhoneGithub
from .team_phone_push import TeamPhonePush
from .team_phones import TeamPhones
from .team_sync import TEAM_EVENT
from .space_settings import SpaceSettings
from .spend import Spend
from .usage import Usage, open_turn_usage
from .team_turns import SAID, SAY_FAILED, TeamTurns, parse_chat, parts

MODE = TEAM_MODE
# The machine code of the refusal stays `team_only`, because the app reads it (refuse).
REFUSAL = 'Coconuts on this Mac does not serve this request.'
MAX_HOME = 4096
HOME = 'Give the agent folder of the agent as a full path that starts with /.'
TEAM_FOLDER = 'Give the folder of the company as a full path that starts with /.'
TEAM_PAGE = 'Each page of an agent here is for the people of its companies. Save the page with audience "people".'
UNKNOWN_HOME = ('This agent folder is not the home of an agent of this Mac. Declare the agent first: coconuts agent new '
                '<name> --home <path>.')
CHAT_CONNECTED = ('The agent folder of the agent {name} has the chat of Coconuts. Run coconuts agent disconnect-chat '
                  '{name} first, then remove the agent.')
NO_BOT = {'name': None, 'avatar': '', 'color': ''}
# The answer to a send of an agent that names no person (gateway_message, gateway_file): an alert or a report for the
# whole space. A space has no chat of people since 2026-12-04.
NO_PERSON = ('A company has no chat for everyone, so Coconuts sent nothing. Write a thing that needs a person as a GitHub '
             'issue, or send it to the direct chat of that person. Write a report as a page.')
# A send of an agent that carries an ask or a close: the question of a person is a GitHub issue since 2026-12-10.
OLD_QUESTION = ('A question for a person is a GitHub issue now, so this send carries no ask and no close. Open an '
                'issue on the private repo and ask there.')
COMMIT = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
PROJECT = Path(__file__).resolve().parents[2]


def checked_home(value, refusal: str = HOME) -> str:
    """The real path of an agent folder, or of a space folder, that a caller names. Only the text is checked."""
    if not unicode_text(value) or not 0 < len(value) <= MAX_HOME or '\0' in value or not os.path.isabs(value):
        raise ServiceError(400, refusal)
    return os.path.realpath(value)


def checked_folder(value) -> str:
    """The real path of the folder of a space, which must exist, so its identity is its device and inode."""
    folder = checked_home(value, TEAM_FOLDER)
    if not os.path.isdir(folder):
        raise ServiceError(400, 'The folder does not exist.')
    return folder


def default_home() -> str:
    """The agents folder of this process: COCONUT_AGENTS_HOME, else the folder of an earlier version."""
    return checked_home(os.environ.get('COCONUT_AGENTS_HOME') or os.environ.get('HERMES_HOME')
                        or os.path.expanduser('~/.hermes'))


def code_version(project: Path) -> str | None:
    """The commit of the Coconuts checkout, read from its git files, or None for a folder that is not a checkout.

    No git process runs, because the only child process of this service is the team helper.
    """
    try:
        git = project / '.git'
        if git.is_file():
            # A worktree: the file names the git folder of the worktree, and its `commondir` names the shared one.
            text = git.read_text().strip()
            if not text.startswith('gitdir: '):
                return None
            git = (project / text.removeprefix('gitdir: ')).resolve()
        head = (git / 'HEAD').read_text().strip()
        common = (git / (git / 'commondir').read_text().strip()).resolve() if (git / 'commondir').is_file() else git
        if head.startswith('ref: '):
            ref = head.removeprefix('ref: ')
            loose = next((folder / ref for folder in (git, common) if (folder / ref).is_file()), None)
            if loose is not None:
                head = loose.read_text().strip()
            else:
                packed = (common / 'packed-refs').read_text().splitlines()
                head = next((line.split(' ', 1)[0] for line in packed if line.endswith(' ' + ref)), '')
        return head if COMMIT.fullmatch(head) else None
    except (OSError, UnicodeDecodeError):
        return None


class Service(ViewAs, MemberPrefs, SpaceSettings, TeamGroups, TeamPhoneGithub, TeamPhonePush, TeamPhoneFiles,
              TeamPhonePages, TeamPhonePeople, TeamPhones, TeamTurns, Documents, Team, Usage, Spend):
    """The one service object. server.Handler serves it with Handler._service_routes."""

    # An update waits for a running turn of an agent (TeamTurns._team_poll_drain, host.drain_for_update).
    drains = True
    restart_enabled = False
    # What the phone of a member can do here (`has` of GET /v1/state, TeamPhones.phone_request): its own layout
    # (TeamPhoneFiles._phone_layout), its notification settings and work hours (team_phone_push.py) and the list of
    # pages (_phone_library), and its deleted chats (TeamPhones._phone_threads). `phone_request` serves no choice of a
    # main agent.
    has = {'layout': True, 'main_agent': False, 'deleted_chats': True, 'work_hours': True, 'all_pages': True}

    def __init__(self, data_dir, phones: bool = False):
        self.root, self.process_lock = take_data_folder(data_dir)
        check_data_folder(self.root, self.process_lock)
        try:
            self.db = open_store(self.root, timeout=10)
        except BaseException:
            release_data_folder(self.process_lock)
            raise
        try:
            # The mark makes this folder the folder of this service (service_base.check_data_folder).
            self.db.executescript(MODE_MARK)
            # The tables of the agents, the pages and the spaces.
            self.db.execute('CREATE TABLE IF NOT EXISTS bots (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            self.db.executescript(DOCUMENTS_SCHEMA)
            self.db.executescript(TEAM_SCHEMA)
            # The rows of `coconuts usage record` (usage.record_outside_run) and of the `usage` of a gateway `done`.
            open_turn_usage(self.db)
        except BaseException:
            self.db.close()
            release_data_folder(self.process_lock)
            raise
        # The code that runs: a `git pull` while it runs changes the checkout, not this process.
        self.version = code_version(PROJECT)
        self.lock = threading.RLock()
        self.stopping = threading.Event()
        # Handler._service_routes serves the poll, the events and the messages of the adapter of the harness.
        self.gateway_bridge = GatewayBridge(self.root)
        # The `usage` of a `done` of a turn of a space (usage.record_gateway_usage).
        self.gateway_bridge.spent = self.record_gateway_usage
        # A Mac from before the runner of Coconuts keeps its outside adapter (gateway_bridge.Homes). The setting file
        # of the harness says that a person chose one (GatewayBridge.seed).
        self.gateway_bridge.seed((agent['home'] for agent in self._all('bots') if agent.get('chat') is True),
                                 person=runner_setting(self.root)[1])
        self._init_team()
        self._init_team_turns()
        # The setting `team-phones`: the phones of the members (team_phones.py).
        self._init_team_phones(phones)

    # What the space modules, Documents and Usage need of a service

    @contextlib.contextmanager
    def _read_view(self):
        # One connection serves each thread here, so a read holds the service lock.
        with self.lock:
            yield self

    def _read_transaction(self):
        return contextlib.nullcontext()

    @contextlib.contextmanager
    def transaction(self):
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                yield
                self.db.execute('COMMIT')
            except BaseException:
                self.db.execute('ROLLBACK')
                raise

    def _all(self, table: str) -> list[dict]:
        with self.lock:
            return [json.loads(row[0]) for row in self.db.execute(f'SELECT data FROM {table} ORDER BY rowid')]

    def _get(self, table: str, object_id: str) -> dict:
        with self.lock:
            row = self.db.execute(f'SELECT data FROM {table} WHERE id=?', (object_id,)).fetchone()
        if not row:
            noun = 'Agent' if table == 'bots' else table[:-1].capitalize()
            raise ServiceError(404, f'{noun} was not found.')
        return json.loads(row[0])

    def _put(self, table: str, obj: dict):
        self.db.execute(f'INSERT INTO {table}(id,data) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data',
                        (obj['id'], encoded(obj)))

    def _event(self, event_type: str, data: dict, bot_id: str | None = None, task_id: str | None = None):
        """No event is kept. A phone of a member reads
        only its chats, so it learns only that its space changed (team_phones.py), and a table that only grows would
        fill the disk of a Mac that runs for months. TEAM_EVENT and BOT_DIRECTS_EVENT (a change of a chat with an agent
        in the log) move the cursor of each phone of the space. The event does not name the member. So each phone of
        the space reads its state once more. A chat of two people is not on a phone, so DIRECTS_EVENT moves no cursor.
        The caller holds the service lock."""
        if event_type in (TEAM_EVENT, BOT_DIRECTS_EVENT):
            self._phones_tell(room=data.get('team'))

    # The process

    def refuse(self):
        raise ServiceError(503, REFUSAL, code='team_only')

    clear_service_drain = ServiceRestart.clear_service_drain

    def start(self):
        self._start_team()
        self._start_team_turns()

    def close(self):
        self.stopping.set()
        # A running turn ends at once, and the trigger keeps `started`: the next start posts the notice.
        self.gateway_bridge.close()
        self._close_team_turns()
        self._close_team()
        with self.lock:
            self.db.close()
            release_data_folder(self.process_lock)

    # Routes

    def _team_route(self, method: str, path: str, data: dict) -> dict:
        parts = path.strip('/').split('/')[2:]
        if parts == ['status'] and method == 'GET':
            return self.team_status()
        if parts == ['bots'] and method == 'GET':
            return {'bots': self.team_mac_bots()}
        if parts == ['bots'] and method == 'POST':
            return self.team_declare_bot(data)
        if len(parts) == 2 and parts[0] == 'bots' and method == 'PATCH':
            return self.team_change_bot(parts[1], data)
        if len(parts) == 2 and parts[0] == 'bots' and method == 'DELETE':
            return self.team_remove_bot(parts[1])
        return super()._team_route(method, path, data)

    def team_rooms(self, direct: bool = False) -> dict:
        """Team.team_rooms with the mode, which an older Mac app and tool read."""
        return dict(super().team_rooms(), mode=MODE)

    def team_status(self) -> dict:
        """GET /v1/team/status: what this service is and how its spaces are, for a tool and for a person."""
        answer = self.team_rooms()
        spaces = [{'room': space['room'], 'name': space['name'], 'state': space['state'], 'members': len(space['members']),
                  'bots': len(space['bots']), 'synced_at': space['sync']['synced_at'], 'error': space['sync']['error'],
                  'socket': space['sync']['socket']} for space in answer['rooms']]
        with self.lock:
            chat = sum(agent.get('chat') is True for agent in self._all('bots'))
        return {'mode': MODE, 'version': self.version, 'helper': answer['helper'], 'bots': len(answer['mac_bots']),
                'chat_bots': chat, 'rooms': spaces}

    def team_mac_bots(self) -> list[dict]:
        with self.lock:
            return [self._agent_view(agent) for agent in self._all('bots')]

    def _agent_view(self, agent: dict) -> dict:
        """An agent record with the spaces that it is shared with. The caller holds the service lock."""
        return {'id': agent['id'], 'name': agent['name'], 'avatar': agent['avatar'], 'color': agent['color'],
                'home': agent['home'], 'folder': agent.get('folder'), 'chat': agent.get('chat') is True,
                'plugin': agent.get('plugin') is True,
                'teams': self.team_store.rooms_of(agent['id']),
                'adapter': self.gateway_bridge.connected(agent['home']),
                # An outside adapter ever polled for the home, so the runner of Coconuts takes no turn there.
                'outside': self.gateway_bridge.outside(agent['home']),
                'lacking': self.gateway_bridge.lacking_of(agent['home'])}

    def team_declare_bot(self, data: dict) -> dict:
        """Declare an agent for the agent folder that it stands for. One home has one agent, and one name one agent, because
        a tool finds an agent by its name."""
        fields = member_profile(data, NO_BOT, field='name', noun='the name of the agent')
        home = checked_home(data['home']) if 'home' in data else default_home()
        with self.transaction():
            self._check_agent(fields['name'], home)
            self._check_folder(home)
            # The agent answers in the team chat only after the step that connects it to its agent.
            agent = dict(fields, id=uid(), home=home, chat=False, archived=False, created_at=now())
            self._put('bots', agent)
            return {'bot': self._agent_view(agent)}

    def team_change_bot(self, bot_id: str, data: dict) -> dict:
        """Change the name, the avatar, the color or `chat` of an agent. The next pass writes its `bot` entry in each
        space. Only `coconuts agent connect-chat` sets `chat` true, and `disconnect-chat` sets it false. An agent whose
        chat goes off stops its running turns and queues no new trigger."""
        if 'home' in data:
            raise ServiceError(400, 'An agent keeps its agent folder. Remove the agent, then declare it again with the new '
                                    'home.')
        for flag in ('chat', 'plugin'):
            if flag in data and not isinstance(data[flag], bool):
                raise ServiceError(400, f'Give {flag} as true or false.')
        with self.transaction():
            agent = self._declared_agent(bot_id)
            agent.update(member_profile(data, agent, field='name', noun='the name of the agent'))
            if data.get('chat') is True and agent.get('chat') is not True:
                # The wait in which an outside adapter of the home can poll first begins now (gateway_bridge.began).
                self.gateway_bridge.began(agent['home'])
            for flag in ('chat', 'plugin'):
                if flag in data:
                    agent[flag] = data[flag]
            if 'folder' in data:
                folder = checked_folder(data['folder'])
                if folder != agent.get('folder'):
                    if isinstance(self._pages, FilePages) and any(scan(self._pages.home(agent), False)):
                        raise ServiceError(409, 'Coconuts found pages of the agent in its folder, or could not read it. '
                                                'Move them with --back and --move.')
                    self._check_folder(folder, bot_id)
                agent['folder'] = folder
            self._check_agent(agent['name'], agent['home'], agent['id'])
            self._put('bots', agent)
            answer = {'bot': self._agent_view(agent)}
        if data.get('chat') is False:
            self._team_stop_turns(bot=bot_id)
        self.team_wake()
        return answer

    def team_remove_bot(self, bot_id: str) -> dict:
        """Remove an agent and its pages. It first stops sharing the agent with each space, as team_unshare does, in the
        same transaction. The next pass replaces its entries with `delete` entries."""
        with self.transaction():
            agent = self._declared_agent(bot_id)
            # The agent still answers, or has the mark of an earlier version. `disconnect-chat` clears both.
            if agent.get('chat') is True or agent.get('plugin') is True:
                raise ServiceError(409, CHAT_CONNECTED.format(name=agent['name']))
            for space in self.team_store.rooms_of(bot_id):
                self.team_store.unshare(space, bot_id)
            # The page files of a space folder stay. The sync deletes their entries.
            if not (isinstance(self._pages, FilePages) and agent.get('folder')):
                self._remove_agent_pages(bot_id)
            self.db.execute('DELETE FROM bots WHERE id=?', (bot_id,))
        self.team_wake()
        return {'bot': bot_id, 'removed': True}

    def _declared_agent(self, bot_id: str) -> dict:
        agent = self._team_agent(bot_id) if unicode_text(bot_id) else None
        if agent is None:
            raise ServiceError(404, 'This Mac has no agent with this ID.')
        return agent

    def _check_agent(self, name: str, home: str, bot_id: str | None = None) -> None:
        """Refuse a second agent for one home or one name. The caller holds the transaction."""
        for other in self._all('bots'):
            if other['id'] == bot_id:
                continue
            if other['home'] == home:
                raise ServiceError(409, f'The agent {other["name"]} already stands for this agent folder. An agent folder '
                                        'has one agent.')
            if other['name'].casefold() == name.casefold():
                raise ServiceError(409, f'This Mac already has an agent with the name {other["name"]}. Choose another '
                                        'name.')

    def _check_folder(self, folder: str, bot_id: str | None = None) -> None:
        """Refuse a folder of pages that another agent has, or whose pages/ holds pages or cannot be read. The caller
        holds the transaction."""
        if taken(self._all('bots'), bot_id, folder):
            raise ServiceError(409, 'Another agent has this folder.')
        if isinstance(self._pages, FilePages) and any(scan(folder, False)):
            raise ServiceError(409, 'The folder has pages of another agent.')

    def gateway_document(self, data: dict) -> dict:
        """POST /v1/gateway/document: a page of a declared agent for its spaces. The rules are those of
        Documents.publish_page, and each page names the audience "team"."""
        # The raw text, as at the declaration: a strip would change a home whose folder name ends with a space.
        home = checked_home(data.get('home'))
        if data.get('audience') == 'people':
            # The word that a person reads and types. The stored value and each answer keep `team`.
            data = dict(data, audience='team')
        if data.get('audience') != 'team':
            raise ServiceError(400, TEAM_PAGE)
        return self.publish_page(self._home_agent(home), data)

    def gateway_document_delete(self, data: dict) -> dict:
        """DELETE /v1/gateway/document: the tooling deletes a page of a declared agent (Documents.unpublish_page). A
        delete names no audience. The next pass of the sync replaces the entry of a space page with a `delete` entry."""
        return self.unpublish_page(self._home_agent(checked_home(data.get('home'))), data)

    def _home_agent(self, home: str) -> str:
        """The ID of the declared agent of a checked home, or the reason to refuse it."""
        with self.lock:
            row = self.db.execute("SELECT id FROM bots WHERE json_extract(data, '$.home')=?", (home,)).fetchone()
        if row is None:
            raise ServiceError(404, UNKNOWN_HOME)
        return row[0]

    def gateway_file(self, data: dict) -> dict:
        """POST /v1/gateway/files: a file of an agent for the direct chat of a phone member (_phone_gateway_file), with
        its home and chat checked. A space has no chat of people, so a file for another chat answers 409 with
        NO_PERSON."""
        home, chat = data.get('home'), parse_chat(data.get('chat_id'))
        if not isinstance(home, str) or chat is None:
            raise ServiceError(400, 'Name the home and the chat.')
        bot_id, direct = chat[1], chat[3]
        with self.lock:
            agent = self._team_agent(bot_id) if unicode_text(bot_id) else None
        if agent is None or agent['home'] != os.path.realpath(home):
            raise ServiceError(404, 'This chat is not a chat of an agent of this agent folder.')
        if direct is None:
            raise ServiceError(409, NO_PERSON)
        return self._phone_gateway_file(data, str(data.get('chat_id')), chat, agent)

    def gateway_message(self, data: dict) -> dict:
        """POST /v1/gateway/messages: a send of the harness in a chat of the space outside a turn of Coconuts, for example the
        reply of its own turn after a background process. A send is a direct message of the agent to the person of the
        direct chat of the chat ID, while that person is in the member list (TeamTurns._team_say). Its entry ID comes
        from the message ID of the harness, so a send that the adapter repeats adds none. A message is complete, so an
        edit and a delete change nothing. The answer is `recorded: false` with a reason when the log does not have each
        part of the text. After a failure of the relay or the helper it also has `retry: true`: a repeat with the same
        message ID can write the missing parts. The sender of a cron run without a gateway repeats then, and gives the
        reason of a last failure to the harness.

        A space has no chat of people since 2026-12-04. So a plain send to the Team chat or a named chat, also an alert or
        a report that names no person, is `recorded: false` with NO_PERSON, and nothing goes to every member.

        A question for a person is a GitHub issue since 2026-12-10, so a send carries no `ask` and no `close`: a send
        with either of them is `recorded: false` with OLD_QUESTION. A step of several parts is a message in the direct
        chat, and `recorded: true` is the answer only when the log has every part."""
        home, chat, message_id = data.get('home'), parse_chat(data.get('chat_id')), data.get('message_id')
        if not isinstance(home, str) or chat is None or not isinstance(message_id, str):
            raise ServiceError(400, 'Name the home, the chat and the message.')
        space, bot_id, _, direct, thread = chat
        with self.lock:
            agent = self._team_agent(bot_id) if unicode_text(bot_id) else None
        if agent is None or agent['home'] != os.path.realpath(home):
            raise ServiceError(404, 'This chat is not a chat of an agent of this agent folder.')
        text = data.get('text')
        # Before the check of the text: an older sender gave a question or a close with no text of its own.
        if data.get('ask') is not None or data.get('close') is not None:
            return {'recorded': False, 'reason': OLD_QUESTION}
        if data.get('kind') != 'send' or not isinstance(text, str) or not text.strip():
            return {'recorded': False, 'reason': 'A message of an agent is complete. It takes no edit.'}
        with self.lock:
            room_row = self.team_store.room(space)
            answers = room_row is not None and bot_id in dict(self.team_store.answering(space))
            # A send to a person who left goes nowhere.
            gone = answers and direct is not None and (direct == room_row['member'] or (
                self._team_person(space, direct) is None and self._group(space, direct) is None))
        if not answers or room_row['state'] != ACTIVE or gone:
            return {'recorded': False, 'reason': 'The agent does not answer in this chat.'}
        if direct is None:
            return {'recorded': False, 'reason': NO_PERSON}
        pieces = parts(text)
        shown, result = 0, SAID
        for number, piece in enumerate(pieces):
            # A send outside a turn answers no message, so no request must still stand: only the agent must answer.
            # A part that the log did not take stops the send, so the chat shows no later part before it.
            result = self._team_say(space, bot_id, message_id, number, piece, request=False, direct=direct,
                                    thread=thread)
            if result != SAID:
                break
            shown += 1
        if shown == len(pieces):
            return {'recorded': True}
        answer = {'recorded': False}
        if shown:
            # `shown`: the chat shows the first parts, so a send under a new message ID would show them two times.
            answer.update(reason=f'The chat shows only {shown} of {len(pieces)} parts of this message.', shown=shown)
        elif result == SAY_FAILED:
            answer['reason'] = 'The log of the company did not take this message.'
        else:
            answer['reason'] = 'The agent does not answer in this chat.'
        if result == SAY_FAILED:
            answer['retry'] = True
        return answer
