# Architecture

Coconuts has three parts:

- The Exact app on the phone (`exact/`, see [Coconuts on Exact](exact.md)).
- The one service on the Mac (`backend/coconut/service.py`). `python3 -m coconut` starts it.
- Coconut.app without a window (`mac/`): the login items, the updates and the `coconut` tool.

The service runs no agent itself. The harness of each agent runs its turns. An adapter of that harness takes each
turn from the service over the `/v1/gateway/*` routes (`backend/coconut/gateway_bridge.py`). The runner of Coconuts
(`backend/coconut/runner/`) is one adapter: the service starts it as a child process, unless the setting `harness`
says `off`. The phone of a member
reaches the service through an end-to-end encrypted relay tunnel. It never reads the output of a harness.

## Ownership

| Data | Owner |
| --- | --- |
| Agent record | The `bots` table: ID, name, avatar, color, the agent folder (`home`), the company folder (`folder`), `chat` and `plugin` (`POST` and `PATCH /v1/team/bots`) |
| The files of an agent | The agent folder. The service changes no file there, except the pages with `pages_in_files` |
| What an agent cannot finish | One GitHub issue in the repository of the company, assigned to the member who can unblock it (`docs/issues.md`); Coconuts keeps no copy, no board and no card |
| Limits of parallel work | One turn at a time in each chat (`team_store.TRIGGER_CHAT`), and at most 4 chats of one agent at the same time (`team_turns.BOT_TURNS`) |
| Companies, their members and the copy of each team log | Coconuts SQLite database (`team_*` tables), copied from the relay. See [team log](team-log.md#mac). |
| Keys and member tokens of the companies | One private file for each company in `<data>/team` |
| Phones of the members | Only with the setting `team-phones`: the tables `devices` and `team_phones`. See [Phones of a Mac with no person](team-log.md#phones-of-a-mac-with-no-person). |
| Settings of a company | What the company shows its people (`backend/coconut/space_settings.py`, `coconuts company settings`). The layouts that a member chooses from, each with its tabs or the one bar, and the default: `layouts` and `default` of the company's `layout.json`, in the folder of the company. The switches for the whole company (`ai_spend`, `group_chats`, `chat_costs`, and `release_log`, which only the agent reads, for the log of releases on the Product page): `<data>/spaces/<company ID>/settings.json`; a company without the file has each on. The choice of a member is `layout` of the member's own `layout.json` |
| Views as a member | `<data>/spaces/<company ID>/view-as.log`: one line for each time that a member started to look at the app as another member (`backend/coconut/view_as.py`, `coconuts member views`) |
| Files of a phone member | `<data>/members/<member ID>/`: `layout.json`, `notifications.json`, `files/`, and the folders `calendar` and `pages` that `team_turns.member_rules` makes. A member of before 2026-12-10 also has a `blockers` folder, which holds nothing new and which nothing reads |
| Pages | The rows `documents` and `document_versions`, or files with `pages_in_files` (see [Pages as files](#pages-as-files)) |
| Usage | The `turn_usage` table (`backend/coconut/usage.py`) |

## Business

Coconuts has no business screens. The reports, the risk reviews, the support screens, the to-do lists and the GitHub
item pages left the code on 2026-12-04. A screen for one company is a page that its agent writes (AGENTS.md).

## Recovery of a turn

A message of a member to an agent is a trigger (`team_triggers`). A trigger runs at most 2 times (`team_turns.RUNS`).

- A restart of the service or of the harness can stop a run. The trigger then takes its place in the queue again.
- The next run starts with one line (`team_turns.AGAIN`): the stopped run can have done a step with an effect, so the
  agent checks what is done before it repeats a step.
- After the last run, the agent writes `team_turns.UNFINISHED` into the chat.
- A turn stops after 2 hours (`team_turns.TURN_SECONDS`).

Coconuts does not promise exactly-once execution of a shell command or an external service.

## Chats and sessions

Each chat of an agent with a member has its own session in the harness. The chat ID is
`<bot>:team:<room>:direct:<member>`, and a conversation that the member started adds `:<thread>`
(`team_turns.chat_id`). So two agents and two conversations never share a session.

In a direct chat, the service makes the private folder `<data>/members/<member ID>/` of the member. The rules of the
turn tell the agent to keep its notes about the member there (`team_turns.member_rules`). Until a sandbox enforces
it, only these rules keep the members apart. `coconuts confine` runs one command of an agent in a macOS sandbox (see
[Confined runs of an agent of a company](install-and-update.md#confined-runs-of-an-agent-of-a-company)).

### The title of a conversation

The first message of a conversation of a phone member gives its title: the first line with text, at most 72
characters (`agent_chats.chat_title`). With the file `<data>/connections/title.json`, a small model names the
conversation better (`agent_chats.model_title`, `TeamPhones._phone_model_title`).

- The file has the fields of `decide.json`: `url`, `model`, and `key` or `key_file` (`decide._settings`). With
  `key_name`, `key_file` is an env file, and the key is the value of that name (`runtime_environment.py`).
- The file and the key file must be regular files that only the owner can read (mode 0600).
- `url` is a chat completions endpoint: `https`, or `http` to `127.0.0.1` or `localhost` only.
- A background thread sends the first 2,000 characters of the message as data. It waits 10 seconds at most and never
  retries. One title call runs at a time.
- The service writes the answer only while the conversation keeps its first-line title.
- Each call writes one row of `turn_usage` under the agent `title`.
- Without the file there is no call. A fault leaves one log line and the first-line title.

## How turns run

The harness of each agent runs each turn. The service gives the turn to the adapter of that harness through
the gateway bridge (`gateway_bridge.GatewayBridge.submit_turn`).

- The adapter polls `POST /v1/gateway/poll` for the turns of one agent folder, with the token of
  `<data>/gateway/bridge.json`.
- The adapter reports what the harness does with `POST /v1/gateway/events`: `typing`, `draft`, `send`, `edit`, `delete`, `tool`
  and `done`. The service writes each complete reply into the chat. A `draft` is the text that the agent writes now,
  whole so far: the service keeps it in memory for the phone of the member and writes none of it into the chat (the
  mote harness sends its pieces; the Claude Code harness sends complete messages only).
- A turn has no tool of Coconuts: `POST /v1/gateway/tools` (`team_turns.TeamTurns.gateway_tool`) answers 409 for every
  tool since 2026-12-10, because a question for a person is a GitHub issue (`docs/issues.md`).
- Outside a turn, the harness sends a message or a file into the chat of a member with `POST /v1/gateway/messages` and
  `POST /v1/gateway/files` (`Service.gateway_message`, `Service.gateway_file`).
- When no adapter takes the turn for 2 minutes, the agent writes `team_turns.UNAVAILABLE` into the chat
  (`team_turns.ADAPTER_SECONDS`). When the harness lacks a part of the chat, the agent writes `team_turns.OUTDATED`.

### The runner of Coconuts

Coconuts brings one adapter with it: the runner (`backend/coconut/runner/`). It is on by default, with mote. The
setting is the file `<data>/harness`: `mote`, `claude-code` or `off`. Without the file it is `mote`.
`python -m coconut.runner use <name> --data-dir <data>` writes the file, and the service reads it at its start.

- Unless the setting is `off`, the service starts `python -m coconut.runner run` as a child process
  (`runner.RunnerChild`), as it starts the relay sidecar, and stops it at its own stop. A runner whose service is gone
  ends by itself.
- The runner asks the service for the agents of the Mac (`GET /v1/team/bots`) and polls for the home of each agent
  whose chat is connected. It marks each poll with `bundled: true`. Each other adapter is an outside adapter.

A home has one answerer. The file `<data>/runner/homes.json` is the record (`gateway_bridge.Homes`):

- `outside` lists each home for which an outside adapter ever polled. The runner takes no turn of such a home, with no
  limit of time, also when the adapter is silent and after a restart. The runner does not poll for it, and it does not
  count as an adapter of that home. `outside` of an agent in `GET /v1/team/bots` and of a home in `status` says so.
- A Mac whose record has a home in `outside`, and where no person chose a harness, works with outside adapters. There
  each home that the runner never answered counts as a home of an outside adapter, also an agent whose chat goes on
  later and whose adapter did not poll yet.
- A record that cannot be read counts as no record: the file goes to `homes.json.bad`, and the start writes the home
  of each agent with its chat on as `outside` again, and as `unsure`: nobody knows now whether it has an outside
  adapter. That is the safe side, and it stops the runner on a Mac where the runner answered by default. So the log of
  the service, `status` of the runner (`unsure` of a home, and `note`) and the message of the chat when no adapter
  answers there say what a person does: run `coconuts agent use mote --take-over` if this Mac has no program of its own for this agent. A home
  leaves `unsure` when an outside adapter polls for it, and `use` empties it.
- One lost record is different: the data folder has the file `harness`. Only `use` of a person writes that file, no
  outside adapter does, and `use` had emptied `outside`. So the start writes no home as `outside`. Each home has the
  wait of 90 seconds below instead, in which an outside adapter that still runs polls and gets its home back. `chosen`
  stays false, because it would end that wait. The sessions of the runner (`<data>/runner/sessions.json`) are not
  used as such evidence: they are kept by chat, not by home, and they stay when an outside adapter takes a home after
  the runner.
- Each write reads the file again under a lock and syncs it to the disk, so `use` of a person and the running service
  never write over each other. A write that fails, for example on a full disk, loses nothing while the service runs:
  the service keeps the record, reads no older file over it, and writes it again at each later change and at most
  each 5 seconds. A data folder whose `runner/` cannot be written does not stop the start of the service. `status`
  only reads: it makes, moves and writes no file.
- A data folder without the record is from before the runner, or new. At the first start, each agent that already
  answers in its chats got that from an outside adapter, so its home goes into `outside`. So a Mac with an outside
  adapter that updates to the runner sees one new process that takes no turn.
- `bundled` lists each home of which the runner took a turn.
- On a Mac without a home in `outside`, the runner gets no turn of a home for 90 seconds
  (`gateway_bridge.GRACE_SECONDS`) after its first poll for the home, or after the chat of the agent went on, so an
  outside adapter polls first: its poll waits at most 25 seconds, and after a fault it tries again at most 60 seconds
  later. The wait is counted in the running service, so it begins again after a restart, from the first poll of the
  runner for the home. A home in `bundled` has no such wait. A turn that comes in the wait is not dropped: it waits for the end of
  the wait (`team_turns.TeamTurns._team_turn`). At worst, the first message to a new agent in those 90 seconds gets
  its answer up to 90 seconds later. With the runner off, and for a home of an outside adapter, no turn waits longer.
- Only a person empties `outside`: `python -m coconut.runner use mote --take-over` (or `use claude-code --take-over`) does it and sets
  `chosen`, so no home has the wait. It is the step that moves a Mac from an outside adapter to the runner. Stop the
  outside adapter too: one that still polls is in the record again at its next poll, and has the turns again.

- One process of the harness runs one turn, in the agent folder. A chat runs one turn at a time, and other chats run at
  the same time. Each message of the agent goes to the chat at once. `<data>/runner/sessions.json` keeps the session of
  each chat, so the next turn continues it.
- A harness is one module behind one interface (`runner/base.py`): where its program is, whether it is signed in, the
  command line of a run, the line that starts a turn, the line that stops it, and what a line of its output means. The
  loop (`runner/__main__.py`) names no harness.
- `mote` is the harness of a new Mac. Coconuts has a copy of mote in `vendor/mote/` (`scripts/vendor_mote.py`), so the
  Mac needs no install. The agent folder is the home of mote. The key of the model is in `<data>/mote/mote.env`
  (mode 0600) on a new Mac. An agent folder that is a mote home already, with one of the key names in its own `.env`,
  runs with the key of that file, and the runner copies no key from one file to the other. Of a key file, the mote
  process gets only the variables that a provider of mote reads: the key names, the key that the `config.json` names,
  the address of the model (`ANTHROPIC_BASE_URL`, `ANTHROPIC_VERTEX_BASE_URL`, `OPENAI_BASE_URL`) and
  `GOOGLE_APPLICATION_CREDENTIALS`. Such a home stays as it is: mote makes its files only
  in a folder without `config.json`, and the runner writes `config.json` only when the folder is a mote home that
  names no owner, because mote runs no turn without one. That file keeps its mode. A `config.json` of another program
  stays, and the agent says so in the chat: Coconuts did not write there, choose another folder for the agent. A home with `.git` in it gets one commit for each turn:
  mote does that for each home under git (`mote git`), with or without the runner.
- `claude-code` runs `claude -p` with the login of the person on the Mac. Coconuts copies no token.
- A run has full access to the Mac, as the person at the Mac has. mote runs each shell command without a question, and
  Claude Code runs with `--permission-mode bypassPermissions`. The runner starts no confined run.
- A session that the harness no longer has starts a new one, so a chat is never stuck on a lost session. Only the word
  of the harness forgets a session: a run that fails in another way is a failed turn that keeps it.
- Each harness process leads a process group, and `<data>/runner/running.json` names the groups that run. The end of
  a turn kills what is left of its group. A runner that starts ends the groups that a killed runner left, so a session
  never has two processes.
- A harness that is missing or signed out answers with one message in the chat, and the turn ends with it. For mote
  without a key the message is "I cannot answer yet: Coconuts on this Mac is not set up. Open Coconuts on the Mac to
  finish the set-up."
- The runner gives the agent no tool of Coconuts, as no harness does: the agent asks in its reply, or in a GitHub issue.
  It sends no file of an answer into the chat.
- `python -m coconut.runner status --json --data-dir <data>` says for each harness whether it is installed and signed
  in, which one is chosen (`harness`, null when off), whether that is the default (`default`), and the homes of the
  record with `outside`. For mote, `key` says whether the key file has a key, never the key.
- The set-up reads and writes through the same interface (`base.Harness`), so the `coconut` tool and the window name
  no harness. `status --brief [--home <agent folder>]` says only the chosen harness, from files, with no program run:
  whether it is there, whether it has the key that it takes (`has_key`), whether a harness with its own login is
  signed in (`signed_in`, asked at most once a minute and for at most 4 seconds), the homes of `outside`, and the file of the agent folder that says
  who the agent is (`persona`). `key` reads the key of a model from standard input and gives it to the harness
  (`set_key`), and `key --remove` removes it (`remove_key`). While `outside` names a home, and while no record can be read and an agent of this Mac has its chat on,
  `use <harness>` and `key` change nothing and end with status 3, unless a person adds `--take-over`
  (`outside_refusal`, which reads the record and the store and writes nothing). `status --brief` asks Claude Code two
  times in 4 seconds whether it is signed in: no answer is null ("nobody knows"), never "signed out". `coconuts setup --json`, `coconuts agent key` and the
  window call these.
- `python3 scripts/runner_check.py` checks all of this against a service of its own in `/tmp`, with a stand-in for the
  model.

### No board

Coconuts has no board. An agent does the work, and what it cannot finish is a GitHub issue assigned to a member
(`docs/issues.md`). Nothing of Coconuts asks a person a question: no card, no decision, no tool of a turn.

### Usage

The service keeps one row of `turn_usage` for each turn that has tokens or a cost.

- A `done` event with `usage` writes the row of a turn (`usage.record_gateway_usage`). The starter is the member whose
  message started the turn.
- `coconuts usage record` (`POST /v1/agents/<name or ID>/usage`) writes the row of a run that Coconuts did not start
  (`usage.record_outside_run`). Its starter is `system`.
- A model call of Coconuts (the Decisions call, a chat title) writes a row under the agent `decide` or `title`
  (`decide.MODEL_CALLS`).
- A harness can report the totals of its session, not of the turn. The row then keeps those totals, and the turn counts
  the change since the last row of that session (`usage.record_turn_usage`).
- `coconuts spend` (`GET /v1/agents/usage`, `usage.usage_summary`) gives the spend of the last days, by agent, model,
  day and starter. Each member of a company of the Mac can see it: this is the owner's decision (2026-12-06).
- `coconuts spend --by <part>` (`GET /v1/agents/spend?range=day|week|month&tz=<minutes>`, `spend.spend_report`) gives
  the spend over time: the hours of today or the days of a week or a month, with the period before, a pace, and the
  same turns by agent, chat, model and kind of token, with the dearest turns. The phone of a member reads the same
  sums for its company (`GET /v1/team/rooms/<room>/spend`, docs/team-log.md): the section AI spend of Finance. A chat
  of another member has no title in either answer.

A row without a cost gets an estimate when a report reads it (`usage.priced`), never in the table. The tokens are
facts, and prices change.

- The prices, in US dollars per million tokens, come from `backend/coconut/prices.json`. An entry of
  `<data>/prices.json` replaces the entry of the same model and provider.
- A provider of `*` matches any provider. The model ID must match exactly.
- Reasoning tokens cost as output, unless the entry has a `reasoning` price.
- A file with `"placeholder": true` has no prices. A file that cannot be read (a link, a special file, more than 1 MiB,
  or a price that is not a number from 0 to 1,000,000) logs a warning and adds no prices.
- A model without a price, and a row without tokens, keep an unknown cost.
- A new price also changes the cost of past days. A report keeps its answer for 60 seconds (`usage.CACHE_SECONDS`).

### Pages as files

A Library page has two stores, and one settings row chooses the store for the whole Mac. Without the row
`pages_in_files`, Coconuts keeps each page in the rows `documents` and `document_versions` (documents.RowPages). With the
row, each page is a folder `pages/<key>/` in the folder of its agent: `page.json` holds the fields, and `page.md` or
`page.html` holds the current content (page_files.FilePages). The agent folder is the company folder that a person set for
the agent, else its declared home. Documents._pages is the one place that chooses the store, and each caller (the page
routes, the team sync, the page routes of a phone, the page that a direct message is about) goes through it. An agent
can edit its content file directly: the edit becomes a new version when Coconuts next reads the page.

An agent saves and deletes its pages with `coconuts page save|delete`
(`mac/Sources/CoconutKit/PageCommand.swift`). The command calls `POST` and `DELETE /v1/gateway/document` with the
token of the bridge file. The agent folder names the agent. `coconuts page read` calls `POST /v1/gateway/tools` without
a turn, and the service refuses it: the one service has no read outside a turn.

The page IDs, the routes of the apps and the page entries of a company do not change, so a Mac with files and a Mac with
rows share pages as before. The person moves the pages once, with Coconuts stopped:
`python3 -m coconut.page_files --data-dir <dir>` lists the plan and each problem, `--move` writes the files and turns
the row on, and `--back` writes the files back into the rows and turns it off. After every Mac has moved, these go: the
row store and the choice in Documents._pages, the switch, `--move`, `--back`, and the two tables with documents.SCHEMA
(page_files.py lists them).

## The one service

Coconuts has one service (`backend/coconut/service.py`). `python3 -m coconut` starts it. It keeps the companies and the
pages of the agents that the Mac declares. It imports nothing of the harness and changes no harness file. Unless the
setting `harness` says `off`, it starts one child process, the runner, which runs the harness (see
[The runner of Coconuts](#the-runner-of-coconuts)). It pairs the
phones of the members only while the phones of the Mac are on. It does not start on the data folder of an old full
install (`service_base.check_data_folder`). See [the one service](team-log.md#the-one-service).

## Transport

The phone of a member uses the relay tunnel (Noise, see [relay transport](relay-transport.md)), a one-time pairing
code, and a device token bound to the phone key. The service serves the phone only with the setting `team-phones`, on
the tunnel listener (`team_phones.py`).

- The phone reads `GET /v1/updates` with a cursor. The cursor lives in the memory of the service.
- The service keeps no event in a table (`Service._event`).
- The service logs `coconut.request_timing` for each request on the tunnel listener: the route without IDs, the status,
  the time in ms, and the wait of a long poll (`server.request_timing`).
- The service sends the notifications of a member's chat to that member's phones through the relay
  (`team_phone_push.py`). The Mac seals each payload with `<data>/push/sender.key`.

Agent execution and chat storage stay on the Mac.
