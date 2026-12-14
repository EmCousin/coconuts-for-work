# Install Coconuts and update it

The iPhone runs the Exact app (`exact/`). A Mac runs Coconuts and the database.
The app reaches the Mac through Coconuts' relay, end-to-end encrypted. The relay sees route IDs, timing, and sizes, never content. See [the relay transport](relay-transport.md).
The Mac needs no VPN and no open port: Coconuts listens only on `127.0.0.1`, and a sidecar keeps an outgoing connection to the relay.

To install Coconuts, see [Set up a Mac for a company](#set-up-a-mac-for-a-company).
Each host, bundle ID and label on this page is the one of the example company "Acme" (`company.example.json`). The ones of a deployment come from its company file, and a Mac with Coconuts has this page with its own values: see [the company of a deployment](company.md).
The source package never includes keys, agent data, logs, or builds.
FileVault or a restart can require login before the service becomes available.

## The coconut skill

Coconuts ships a skill, `coconut`, in `skills/coconut` of the install folder. It tells an agent how to update Coconuts, pair an iPhone, and find the cause of a problem.

### Commands of the coconuts tool for a company

A Mac with no person at it can join a company from a message, as `coconuts member pair <code>` pairs an iPhone. The harness runs these commands of `Coconut.app/Contents/Helpers/coconuts`:

| Command | What it does |
|---|---|
| `coconuts company` | Prints the companies of this Mac: the name, the ID, the state, the admin, the members, the agents, and the sync error. `--json` prints the answer of the service. |
| `coconuts company create <name> [--member-name <text>] [--json]` | Makes a company. This Mac is its admin. `--member-name` is your name in the member list. |
| `coconuts setup [--json]` | Prints where the set-up of this Mac stands, and the next step. See [the setup window](../mac/README.md#the-setup-window). |
| `coconuts setup company [--you <name>] [--company <name>] [--agent <name>] [--folder <path>] [--json]` | Makes your company, declares its agent for its folder, adds the agent and connects its chat. A second run is safe. It uses only a company of this name that this Mac administers and the agent of this folder; else it makes new ones. |
| `coconuts skills install [--folder <agent folder>]` | Copies the skills that Coconuts ships into `<agent folder>/skills`. It never replaces a skill that a person changed. `coconuts skills list` shows the state of each. |
| `coconuts agent key --stdin [--json]` | Keeps the key of a model for the harness, read from standard input. `--remove` removes it. |
| `coconuts agent use <harness> [--json]` | Chooses the harness of this Mac (`mote`, `claude-code` or `off`), and starts the service again after its running turns. `coconuts agent status` shows each harness. |
| `coconuts github status`, `coconuts github use <owner>/<name>` | Shows `gh`, its account and the repository of the work of the company, and sets that repository in `github.json` of the agent folder. |
| `coconuts company join [--name <text>] [--json]` | Joins a company with the invite link on standard input, in the form of the app (`coconut://team/<token>`) or its web form (`https://coconuts.acme.example/i/<token>`). `--name` is the name of this Mac in the member list. Without it, the service uses "Member". |
| `coconuts agent new <name> [--home <path>] [--json]` | Declares an agent for the agent folder that it stands for. See [Set up a Mac for a company](#set-up-a-mac-for-a-company). |
| `coconuts agent add <agent> [--company <name or ID>] [--json]` | Adds an agent of this Mac to the company. `<agent>` is the ID or the name of the agent. Case does not matter. |
| `coconuts agent remove <agent> [--company <name or ID>] [--json]` | Removes an agent of this Mac from the company. |
| `coconuts agent connect-chat <agent> [--confirm] [--json]` | Lets the agent answer in its direct chats. Without `--confirm`, it prints each change in the agent folder of the agent and changes nothing. See [Let the agent answer in its direct chats](#let-the-agent-answer-in-its-direct-chats). |
| `coconuts agent disconnect-chat <agent> [--json]` | Takes away what `connect-chat` added. |
| `coconuts member [--json]`, `coconuts member remove <ID>` | Prints each phone member of the companies of this Mac, or removes one phone or one member. See [Pair the iPhone](#pair-the-iphone) for `member invite` and `member pair`. |
| `coconuts chat [--company <name or ID>] [--json]` | With the phones on: prints each group chat of the company, with its ID, its members and its agent. |
| `coconuts chat create <name> --creator <member> --with <member>[,<member>]... [--agent <name>] [--company <name or ID>]` | Makes a group chat of phone members, as the member after `--creator` would on the phone ([the team log](team-log.md#group-chats-of-phone-members)). Without `--agent`, the chat has no agent. |
| `coconuts chat add <chat> <member>[,<member>]... [--company <name or ID>] [--json]` | Adds phone members to a group chat. `<chat>` is the ID of the chat, or a name that only one chat has. A new member sees the older messages too. |
| `coconuts chat remove <chat> <member>[,<member>]... [--company <name or ID>] [--json]` | Removes members from a group chat: they no longer see it. When the member who made the chat goes, the member who is in it the longest takes that place. The last member is never removed: that member leaves the chat on the phone, and the chat goes with its messages. |
| `coconuts chat send <chat> --agent <agent> --text <text> \| --file <path or -> [--company <name or ID>] [--json]`, `coconuts chat send --to <member> --agent <agent> ...` | Writes a message of an agent of this Mac, outside a turn: into a group chat of that agent, or with `--to` into its direct chat with a phone member. `--file -` reads the message from standard input. The message starts no turn. No form writes a message in the name of a member: the words of a person are only theirs. |
| `coconuts spend [--days <N>] [--json]` | Prints the spend of the agents of this Mac as JSON. |
| `coconuts spend --by hour\|day\|agent\|chat\|model\|kind\|turn [--range day\|week\|month] [--tz <minutes>] [--json]` | Prints the spend over time as a table: by hour or by day, or the same turns by agent, chat, model or kind of token, or the dearest turns. With `--json`, one object. |
| `coconuts company leave --confirm <name of the company> [--company <name or ID>] [--json]` | Leaves the company, and deletes its copy and its keys on this Mac. The name after `--confirm` chooses the company; `--company <ID>` is necessary only when two companies of this Mac have the same name. Without `--confirm`, it prints what a leave does and the exact command for each company. |
| `coconuts company settings [--company <name or ID>] [--json]` | Prints what the company shows its people: each layout that a member can choose, with its tabs in their order or the one bar, the default layout, each project, and each feature, on or off. |
| `coconuts company settings set <setting> <value> [<setting> <value>]... [--company <name or ID>] [--json]` | Changes settings of the company, and the phones of its members follow. A setting is `layout.<ID> '<JSON object>'` (a new layout, or the layout with this ID as the object says: `{"name", "oneBar", "tabs"}`, where a tab is `{"kind": "page", "name", "symbol", "key"}` with the key of a page or `{"kind": "chat", "name", "symbol"}` for the chats; at most 12 tabs, in any order), `layout.<ID> remove` (its members are on the default), `layouts <ID>,<ID>...` (the order), `default <ID>` (the layout of a member who chose none), `project.<ID> '<name>'` (a project of the company, such as a business or a product of it, or its new name: a new chat may start in it, and it has its own folder `projects/<ID>` in the folder of the company; at most 20, an ID of a-z, 0-9 and -), `project.<ID> remove` (the project leaves the list; its folder and its chats stay), or `feature.<ai_spend\|group_chats\|chat_costs> on\|off` (the AI spend on Finance, the group chats, and what a reply and a chat cost, for the whole company). A refusal prints the text of the service, and nothing changes. |
| `coconuts company settings reset [--company <name or ID>] [--json]` | Puts the settings back: each feature on, no project (their folders stay), and the two layouts of a company that set none: One bar, and Default with the tabs that the company had before its first layouts (the service keeps them as `tabsBefore` of the `layout.json` of the company; layouts that were set before it kept them leave Default with the page tabs of the last default layout, and Chat last). It deletes no page, no chat and no file of a member: a member whose layout is gone is on Default. |
| `coconuts member prefs [<member>] [--company <name or ID>] [--json]` | Prints what each phone member of the company chose, so that you know what each person sees: the layout, and whether the member chose it or follows the default of the company, the text size, the notifications, the pins and how many chats have a color. No message and no title of a chat. `<member>` is a member ID or a name that one member has. |
| `coconuts member layout <member> [<layout ID>\|default] [--company <name or ID>] [--json]` | Prints the layout of one phone member. With a layout ID, places the member on that layout of the company: the company sets what its people see. The member can still choose another layout of the company in Settings, and `member prefs` says who set it (`by` is `company`). `default` takes the placement and the own choice away, so the member follows the default of the company. |
| `coconuts member views [--company <name or ID>] [--json]` | Prints who looked at the app as which member of the company, and when, the newest first. Each member of a company can see what another member sees, and each start is one line of the log. |

- The invite link is a secret. The tool reads it only from standard input, and no output of the tool has it. In a terminal, the tool asks for the link and does not show it.
- When this Mac is in more than one company, a command for one company needs `--company`.
- A join that is done already prints "This Mac is already in this company." and exits with 0.
- Each command whose result an agent reads takes `--json`, and then prints one JSON object on standard output and nothing else. `skills/coconut/references/cli.md`, "JSON results", has the fields of each. A failure prints no JSON: its line goes to standard error.
- Each error prints the text of the service and exits with a status that is not 0. A service that does not answer, a service without the team routes, and a Coconuts without its team helper each print one line that says what to do.
- The command is one noun, then a verb, and the noun alone lists. The nouns are the words of the app: company, member, agent, chat, page, spend. The earlier names still work, and the help does not list them: `coconut` for `coconuts`, `space` and `team` for `company` (and `team` for the agent commands), `--space` and `--team` for `--company`, `phones` for `member`, `pair` for `member pair`, `pair-link` for `member invite`, `usage read` for `spend`. `page save --audience team` for `--audience people`. `coconuts help space` and `coconuts help team` say which command each is now. The JSON of `--json` did not change with the names, because agents read it: a company is still `space` (`id`, `name`), `in_space`, `room` and `rooms`, the step of the set-up is still `space`, and the audience of a page is still `team`.
- `COCONUT_INSTALL_DIR` points the tool at another install folder, for example the folder of a test service.

The tool calls the team routes of the service with the token of `<data>/gateway/bridge.json`. See [the team log](team-log.md#mac). `python3 scripts/team.py invite <room>` prints an invite link.

## GitHub access

The Mac needs no GitHub login for the phone. The inbox of a person is the GitHub issues and pull requests assigned to
that person and the pull requests that wait on their review, and the phone asks GitHub itself as that person ([issues.md](issues.md)): the person signs in once in the
app, Settings, GitHub, with the code that GitHub gives, and the phone keeps the token in its Keychain. The Mac reads
nothing of GitHub for the phone, writes nothing, and keeps no token of it.

An agent that works in GitHub uses the login of the `gh` of its terminal, as before. Verify the account from an
agent's terminal:

```sh
gh api user --jq .login
```

Agents must not run `gh auth login`, `gh auth logout`, or `gh auth setup-git`: those commands can change another
GitHub login on the Mac. Coconuts changes no other GitHub login or Git config, and the GitHub sign-in of the phone is
no login of the Mac. A Git rule that rewrites GitHub HTTPS URLs to SSH can still select the Mac account's SSH key;
remove that rule if Coconuts must own all GitHub Git traffic.

## The harness of a Mac

Coconuts runs the agents of a Mac itself, with its runner and mote, the harness that it brings with it (see [The runner of Coconuts](architecture.md#the-runner-of-coconuts)). `<data>` is the data folder of the service, and the commands run in `backend/` of the install folder with Coconuts' Python.

- `python -m coconut.runner status --json --data-dir <data>` says which harness is chosen and whether that is the default, and for each harness whether it is installed and signed in.
- mote needs the key of a model. `coconuts agent key --stdin` reads it from standard input and puts it in `<data>/mote/mote.env` as one line, for example `ANTHROPIC_API_KEY=...`, with mode 0600. Pipe the key (`pbpaste | coconuts agent key --stdin`), and never give it as an argument: an argument shows in `ps` and in the history of the shell. A key alone must start with `sk-ant-`; each other key comes as one line `NAME=key`. `coconuts agent key --remove` removes it. An agent folder that is a mote home already and has the key in its own `.env` runs with that file, also after `coconuts agent key`, and Coconuts copies no key. The runner gives the key to the mote process only, and mote masks its value in what the model reads. mote keeps a key of `<data>/mote/mote.env` out of the environment of the shell commands of the agent. A key in the `.env` of the agent folder is in that environment, as each variable of that file is, with or without the runner. It is no sandbox: a shell command of the agent can read each file of the Mac account, also the key files. Until a key is there, the agent answers each message with one line: "I cannot answer yet: Coconuts on this Mac is not set up. Open Coconuts on the Mac to finish the set-up."
- `coconuts agent use claude-code` (`python -m coconut.runner use claude-code --data-dir <data>`) chooses Claude Code. The command starts the service again when the login item runs it; else start the service again yourself. `coconuts setup` says when Claude Code is signed out. Claude Code uses the login of the Mac account: run `claude auth login` in Terminal once. Coconuts copies no token. Keep `CLAUDE_CONFIG_DIR` unset, so the runner and your Terminal use the same login. A key in the environment of your Terminal (`ANTHROPIC_API_KEY`) does not reach the runner.
- `python -m coconut.runner use off --data-dir <data>` turns the runner off. The file `<data>/harness` holds the choice.
- A run has full access to the Mac: it reads and changes each file that the Mac account can. Use `off` on a Mac where a member of the company may not have that.
- A Mac that already has an adapter of its own for an agent keeps it. After an update to this version, the service starts the runner, and the runner takes no turn of that agent: the record `<data>/runner/homes.json` names the home of each agent that an outside adapter answers, and `status` shows it with `outside: true`. To move such an agent to the runner, stop its adapter, run `coconuts agent use mote --take-over` (`python -m coconut.runner use mote --take-over --data-dir <data>`), and start the service again. Without `--take-over`, `use <harness>` and `key` change nothing on such a Mac and say why, and the guide of the set-up leaves the folder and the model of that agent alone. Only this step of a person empties the record. If Coconuts loses the record (a broken file), it gives the runner no turn of the agents whose chat is on, and `status` and the chat say so: run `coconuts agent use mote --take-over` if this Mac has no program of its own for the agent. `use <harness>` and `key` without `--take-over` change nothing there either, and also not on a Mac that has no record yet while an agent has its chat on. On a Mac where you ran `use` before, the runner answers again by itself, after the 90 seconds below.
- On a Mac without an adapter of its own, the first message to an agent that the runner never answered can wait up to 90 seconds for its answer. The 90 seconds count from the moment its chat went on, or from the first poll of the runner for the agent after a start of the service: so also after a restart, until the runner answered that agent once. In that time an outside adapter can say that it is there. On a Mac that has an adapter of its own for one agent, each new agent counts as an agent of such an adapter until you run `coconuts agent use mote --take-over`.

An agent of an outside adapter signs in to its command-line tools as its harness does it. Claude Code, the GitHub CLI and Codex use the logins of the Mac account (`CODEX_HOME`, `GH_CONFIG_DIR` and the `XDG_*` folders), and Coconuts copies no token. Keep `CLAUDE_CONFIG_DIR` and `CLAUDE_SECURESTORAGE_CONFIG_DIR` unset, so Claude Code and the harness use the same credential store.

## Finish the set-up: the skills, the model and GitHub

After the company and the iPhone, three things are left before the agent is useful: its skills, a model and GitHub. One guide does them in order, `skills/coconut/references/set-up-a-mac.md` of the install folder, and each step is safe to run twice.

- A person presses **Start** in the row "Finish the set-up with Claude Code" of the window of Coconut.app. Terminal opens with Claude Code, which reads the guide and does it. It starts in a folder of Coconuts, not in the agent folder, and it may run only the commands of the guide without a question. It asks one question about the model (a key from the clipboard, or the Claude Code of this Mac) and one about the repository, and it tells the person to run `gh auth login` when `gh` is signed out. The window shows the four parts as they get done. See [the setup window](../mac/README.md#the-setup-window).
- An agent in a terminal reads the same guide. `coconuts setup --json` says where each part stands, in `finish`.

Coconuts copies no login: the key of the model is the agent's own, Claude Code and `gh` sign in as the Mac account, and the phone signs in to GitHub by itself ([GitHub access](#github-access)).

## Pair the iPhone

Install the iPhone app from TestFlight before pairing. See [the iPhone setup](iphone-install.md).

A person at the Mac opens Coconuts (`/Applications/Coconut.app`). Its window shows a code for the iPhone app, then a pairing code: point the camera of the iPhone at it, and the phone pairs by itself. The window turns the phones of the Mac on. The rest of this section is the same pairing in a terminal, for an agent.

The phone of a member of a company pairs with a Mac of that company. Before a pairing, turn the phones of the Mac on: `coconuts settings phones on`.

1. Open Coconuts on the phone. Before a pairing, it shows a one-time code. **Copy** on the code copies a whole sentence for whoever runs the Mac, and **Share** gives it to the system share sheet: "Pair my iPhone with Coconuts on this Mac: run `coconuts member pair <code> <my name>`, with my name in place of <my name>." Send that sentence to the agent of the Mac, in any chat. A phone with an earlier app writes `coconut pair` there, the earlier name of the same command, and it still works.
2. The agent runs `/Applications/Coconut.app/Contents/Helpers/coconuts member pair <code> <member> [<company>]` on the Mac. Add `--of <member ID>` when that member also has a Mac in the company.
3. The phone pairs by itself.

The other way round, when the person cannot send the code to the Mac: run `coconuts member invite <member>` on the Mac. It prints a one-time link (`coconut://pair/…`), the link as a QR code in the terminal, and the path of a PNG of the code, then waits for the phone. On the phone, paste the link into "Or paste a link from your Mac" on the pairing screen, tap **Scan a code** there and point the camera at the QR code, or point the camera app at the code, which opens Coconuts with the link. `--json` prints the link, the PNG path and the expiry, and does not wait. The link works once, for ten minutes: send it only to that member.

The code works once, for ten minutes, and only for the phone that made it. The phone shows a new code when one ends.

To unpair a phone, tap **Unpair this iPhone** at the end of Settings on the phone. The chats leave the phone and stay on the Mac, and the phone shows a new code. The Mac keeps its row of the phone, but the phone no longer has the key. `docs/relay-transport.md`, "Pairing code from the iPhone", describes the protocol.

`curl -fsSL https://coconuts-updates.acme.example/install | bash` (`updates/install.sh`) installs Coconut.app and starts Coconuts. It pairs no phone. Its last lines say to open Coconuts, and give the two commands above for an agent.

## Set up a Mac for a company

A person at the Mac needs no terminal: download Coconut.app, move it to `/Applications` and open it. Its window installs Coconuts, makes your company with its agent, and pairs your iPhone. See [the setup window](../mac/README.md#the-setup-window). The Mac needs Python 3.11 or later, and the window says so when it is missing.

The steps below are for an agent, or for a Mac with no person at it. Use them when a Mac runs an agent, and you want its agent to publish pages for your company or to answer in its direct chats. Coconuts changes the harness of this Mac only when you run `coconuts agent connect-chat --confirm`, or `coconuts setup company`, which connects the chat of the agent that it makes.

You work in a terminal on that Mac, for example over SSH. In the steps, `coconuts` is `/Applications/Coconut.app/Contents/Helpers/coconuts`.

### Before you start

- Install the Python of Homebrew: `brew install python`.
- For notifications on the phones of members, install the Command Line Tools: `xcode-select --install`.
- For a Mac with no person at it, turn on **Prevent automatic sleeping when the display is off** in the Energy settings. A Mac that sleeps drops the relay connection.
- Ask a member of the company for an invite link.

### Install

1. Download Coconut.app from `https://coconuts-updates.acme.example/mac/download`, unzip it, and move it to `/Applications`.
2. Run `open -g /Applications/Coconut.app --args --set-up`.
3. Wait one or two minutes. Then run `coconuts status`. Expect `Service: running (/Users/<you>/Coconut)`.

If macOS asks to allow Coconuts in Login Items, allow it in System Settings → General → Login Items. If Coconuts already runs on this Mac, the set-up does nothing: `open` gives no arguments to an app that runs. To see why, stop the app first with `pkill -x Coconut`, then run step 2 again. If the data folder belongs to an old full Coconuts install, the service refuses to start, and `coconuts status` shows the reason as `Last update error:`.

### Join a company and add an agent

For a new company of your own, run `coconuts setup company` in place of the three steps below. `coconuts setup` then shows where the set-up stands.

1. Run `coconuts company join --name "Reporter Mac"`, then paste the invite link when the command asks for it. An agent pipes the link to the command instead. The link comes as a `coconut://team/<token>` link or as its web form, `https://coconuts.acme.example/i/<token>`: on an iPhone, tapping that link opens Coconuts on the join sheet. Expect `This Mac joined Acme.`
2. Run `coconuts agent new Reporter --home <agent folder>`. Give the full path of the agent folder of your agent.
3. Run `coconuts agent add Reporter`. When this Mac is in more than one company, add `--company "Acme"`.

With pages as files (`python3 -m coconut.page_files`), each page of the agent is a file in the folder of the company, not in the agent folder. Set that folder once: `PATCH /v1/team/bots/<agent ID>` with `{"folder": "<company folder>"}`, or `--folder Reporter=<company folder>` of the move. One folder of a company has one agent. Without it, the pages stay in the agent folder.

### Publish a page

Your agent sends the page to the service on this Mac with `coconuts page save`. The page must name the company as its audience:

```
printf '3 tasks are open.\n' | coconuts page save --home <agent folder> --key weekly-report --title "Weekly report" \
  --audience people --file -
```

The command sends `POST /v1/gateway/document` with the token of `<data>/gateway/bridge.json`, and never prints the token. The other Macs of the company show the page in their Library within a minute.

#### Delete a page

Your agent deletes a page with `coconuts page delete --home <agent folder> --key weekly-report` (`DELETE /v1/gateway/document`). A delete needs no audience. The service removes the page with all its versions. When the agent of this home has no page with this key, the service changes nothing, so a delete is safe to repeat.

The other Macs of the company drop the page from their Library within a minute. This route is the way to delete a page. Do not edit the store of the service by hand.

### Check that it works

Run `coconuts status`. Expect:

```
Service: running (/Users/<you>/Coconut)
Agents: Reporter
Chat of Reporter: off. To turn it on, run: coconuts agent connect-chat Reporter
Company: Acme (active): 3 members, 2 agents, connected
```

A line that needs an action says what to run, for example `Companies: none. To join one, pipe an invite link to: coconuts company join`.

### What the phone of a member shows

The state answer of the service (`GET /v1/state`) has `has`: what a person can do in the company of this Mac. It has five booleans: `layout`, `main_agent`, `deleted_chats`, `work_hours` and `all_pages`. The app shows a row only when the company has its thing. The one service sets all but `main_agent` to true (`Service.has`), because its phone listener serves the layout, the notification settings, the work hours and the deleted chats of each member and the list of pages, and no choice of a main agent. The answer to a phone of a member also has `space_name`, the name of the company. Each route that this listener does not serve (for example the settings) still answers 503 with `code` `team_only`, so an older app and the tools keep working.

### Let the agent answer in its direct chats

Each member of the companies of the agent can then write to the agent in a direct chat, and the agent answers there. A company has no chat for everyone. It is one command for each agent, and you run it. Coconuts never does this by itself, and it never starts, stops or restarts your agent runner.

1. Run `coconuts agent connect-chat Reporter`. It changes nothing yet. It prints what it would do: it sets the chat flag of the agent in the Coconuts service. It changes no file in the agent folder.
2. Run `coconuts agent connect-chat Reporter --confirm`. Expect `The chat of Reporter is connected.`
3. Start the agent, so that it polls the Coconuts service for the turns of its chat (the address file is `<data>/gateway/bridge.json`).
4. Run `coconuts status`. Expect `Chat of Reporter: on. The agent takes the messages.` If the line says `on, but no agent takes the messages`, no agent polls the service: start the agent.

To take it back:

1. Run `coconuts agent disconnect-chat Reporter`. It clears the chat flag, so no new turn starts.

An agent with its chat on cannot be removed, and Coconuts cannot be removed from the Mac: first run `coconuts agent disconnect-chat` for each agent. Each command is safe to run again. Two commands for the same agent do not run at the same time: the second one waits up to 10 seconds, then says that another command for this agent runs and changes nothing.

### Confined runs of an agent of a company

One agent answers each member of a company, so one run must not read what another member owns. The program that starts a run (the agent runner) puts `coconuts confine` before its command line. The promise is no direct read: a run for member A cannot read the private folder or the sessions of member B, and it cannot read the data of Coconuts.

```
coconuts confine [--member <member ID>] [--store <folder>]... [--own <path>]... [--read-only <path>]... -- <command> [<argument>]...
```

The person who sets up the runner names each folder where the harness keeps data of one person as a `--store`, and grants only the part of the current member with `--own`. The tool cannot know these folders: a folder that is not a store stays open to each run. On a Mac with more than one agent of a company, the runner names the stores of every agent home on that Mac, else a run can read the sessions of another agent.

For example, for mote, whose home keeps sessions, large tool results and a notes file for each person:

```
coconuts confine --member <member ID> \
  --store <home>/sessions --own <home>/sessions/<session>. \
  --store <home>/spill --own <home>/spill/<session>/ \
  --store <home>/users --own <home>/users/<member ID>.md \
  -- mote --json --session <session>
```

A store must exist. Name `users/` only when the home has that folder: an older mote has none.

- The run cannot read or write Coconuts' data folder: the store, the logs, the chats, the tunnel, the bridge, and the folders of the members. A confined run has no bridge, so it has no tools of Coconuts.
- With `--member`, the run reads and writes the private folder of that member, `<data>/members/<member ID>/`. The tool makes the folder (mode 0700). It refuses a member ID that is not a member of an active company of this Mac. A run can start in that folder. The command gets the path of the folder in `COCONUT_MEMBER_FOLDER`, and the run can see only the metadata (a stat) of the two folders above it.
- With `--member`, the folder keeps its own history: a git repository in the folder, with no remote. Inside the sandbox, before the command, a small `bash` script runs `git init` when the folder has no `.git`, and `git add -A` and one commit (author `Coconut`, the UTC time as the message) when something changed. So the commit at the start of a run keeps what the earlier run changed. Git there sees no `GIT_` variable of the caller (the command keeps them) and no user or system config, runs no hook and no fsmonitor, reads no attributes or excludes file, and a fault of git never stops the run. A `.git` that is not a real folder, or a merge, a rebase, a cherry-pick, a revert or a sequence of them in progress, or unmerged files, gets no commit. The run of a member can still change `.git` of its own folder, for example its config: that changes only how the history keeps its own files, which the run can copy anyway. Then the script replaces itself with the command, so the process ID stays the same. A run can read the history and put back a file (`git log`, `git checkout <commit> -- <file>`).
- A run can change `.git/config` and `.git/hooks` of the folder of its member. So never run git on that folder outside a confined run: not Coconuts, not a script, not a shell prompt that shows the git status. Such a command could run code that the run left there.
- `--store` names a folder of the harness that keeps the data of all members, for mote `sessions/` and `spill/` of the agent folder. The run cannot read or list it. It can only see that the folder is there. A store must be an existing folder, and it must not overlap the data folder in any spelling (APFS ignores case). The tool refuses a store whose path goes through a symbolic link that root does not own, because a run could replace that link before the next call. The run cannot change the path of the store as given or the folders above it.
- `--own` allows a path in a store again. A path that ends with `/` is a folder, for example `spill/<session>/` for the large tool results of one session (mote reads that folder from `MOTE_SPILL`). Another path is a prefix of file names in one folder, for example `sessions/<session>.` for the files of one session. It opens only regular files: a folder whose name has the prefix stays closed, so a run can neither list it nor move it. The tool refuses a grant that goes through a symbolic link inside the store.
- `--read-only` names a path that the run can read but not change, also inside the folder of the member. Give the files that run later outside the sandbox: the runner itself, the harness and its Python, and `~/Library/LaunchAgents`. The tool always keeps the whole install of Coconuts, Coconut.app, and Coconuts' Python with its site folders read-only. For a symbolic link, the tool keeps the link and the path that it names. So a confined run cannot install a package into that Python.
- The tool refuses a path with a `..` part, because the sandbox and the run could resolve it to different folders.
- The run cannot rename a folder above a denied path, cannot send Apple Events, and cannot open programs through Launch Services.
- The tool closes each open file descriptor above 2 before the run, so a descriptor that the runner left open does not reach the run. It refuses the run when descriptor 0, 1 or 2 can read a file in the data folder or in a store.
- The tool refuses a folder grant that holds a store, and two stores that differ only in case.
- The tool protects the data folder of the install, `<install>/.runtime/host`. When that folder has no `coconut.sqlite3`, or when `coconut.sqlite3` or one of its SQLite files is a symbolic link, the tool refuses the run. A service that you start by hand with another `--data-dir` is not protected.
- When the tool cannot start the sandbox, it exits with 1 and runs nothing. It works only on macOS.

What it does not cover:

- The network, the connectors and the keys in the environment of the run.
- Files that all members share, such as the memory of the agent and its git history. A fact that a run writes there reaches every member.
- The names and the arguments of other processes of the same user.
- The administrator of the Mac, and anybody who can run commands as its user outside a run.
- A symbolic link in the data folder other than the database files. The run can read the target of such a link at its own path. Coconuts makes no such link.
- The profile language of `sandbox-exec` is not a documented or stable interface of Apple. A macOS update can change it.

#### What a confined run does not stop

A confined run can leave code or text that a later process runs or reads outside the sandbox. The tool does not stop this. Examples:

- The shell start files, such as `~/.zprofile`. The coconut tool reads the PATH of the login shell (`LoginEnvironment.loginPath()` in `Launch.swift`).
- The native libraries that Python loads, for example the SQLite library of Homebrew.
- The preference that names the install folder of Coconuts (`defaults write com.acme.coconuts.mac InstallDirectory`, `Install.swift`).
- A symbolic link between the path of Python and the real file, which the tool does not keep read-only.
- The skills, the scripts, the rules and the shared memory of the agent. A run of member A can write an instruction there that a later run of member B follows.

So a run cannot read another member's data directly, but a hostile run can prepare a later read. A guard against a hostile run needs a separate macOS user for each member.

After each macOS update, and after each change of `confine.py`, run the check: `python3 ~/Coconut/scripts/confine_check.py --tool /Applications/Coconut.app/Contents/Helpers/coconut`. It runs each route to the data of another member in a new temporary folder, and prints `PASS` or `FAIL` for each. It also runs the same routes without confinement, which must reach the data, so that the check itself can fail. With `--tool`, the check runs the Swift launcher of that tool with the backend of the checkout that holds the check (it copies `backend/coconut` into its temporary install), not with the backend of the install. So run the check from the same version as the installed tool.

### Update

Coconut.app updates itself, as on every Mac. To update now, run `coconuts update`.

### Remove

1. For each agent whose chat is connected, run `coconuts agent disconnect-chat <agent>`. `coconuts status` lists them. Without this step, the removal stops with a line that names the agents.
2. Leave each company: `coconuts company leave --confirm "Acme"`. Do this for each company. `coconuts company` lists them. Expect `This Mac left Acme.` A Mac that does not leave first stays in the member lists of the other Macs, with its agents and their pages.
3. Stop the app: `pkill -x Coconut`. This sends a signal to the process `Coconut`. An Apple event to quit the app can ask for a permission in a dialog that nobody sees. No login item starts the app again before the next step.
4. Start it to remove Coconuts: `open -g /Applications/Coconut.app --args --remove`. The app removes its login items, its settings and the data of Coconuts, moves `~/Coconut` to the Trash, and quits.
5. Run `coconuts status`. Expect `Service: not installed (/Users/<you>/Coconut)`. A failure shows as `Last update error:`.
6. Delete `/Applications/Coconut.app`.

### For developers

The app reads `--set-up` and `--remove` only when it starts, so a command for an app that runs does nothing. It accepts `--team-only` from an older script, and the flag changes nothing. The app registers two login items: the app and the service. It has no Dock icon and no window. Coconuts has one service (see [the one service](team-log.md#the-one-service)).

- For one release, `coconuts service` sets `COCONUT_MODE=team`, so a backend before 2026-12-07 also starts the one service.
- An update runs no harness check and no skill step. It builds the notification helper only while the phones are on, and checks health on the main listener.
- The one service refuses the data folder of an old full install (`service_base.check_data_folder`).
- `coconuts member pair` needs a code and a member, and the phones on.

## Releases

The release agent starts `mac-release.yml` twice a day. Sparkle in Coconut.app installs a published Mac build on
each Mac. `exact-testflight.yml` ships the iPhone app (`docs/exact.md`).

Sparkle runs only inside the app, and the service keeps running when the person quits the app. So while the app does not
run, the service reads the update feed every 30 minutes, and when a newer build is out it opens the app in the background
with `open -g`, once for each build and only while automatic updates are on (`backend/coconut/app_updates.py`).
Sparkle's check is then overdue, so the app updates at once.

An install of the source waits for another one that runs, for up to 30 minutes, then installs. Sparkle opens the new app
while the install of the earlier app still waits for running turns, and the second install used to fail at once and ran
again only when the app was opened again. When the earlier install put in the same source, the second changes nothing.

## Update the backend

`coconuts update` installs the backend (see [Update](#update)). It can return while the install still runs: the update is done when the `Last update result:` line of `coconuts status` says `installed`, and outside an agent turn `coconuts update --wait` waits for that.
The updater (`scripts/deploy.py`) validates file hashes before changing source files. It stops Coconuts during replacement and preserves its previous service mode.
Before it stops Coconuts, the updater asks a running service to drain. The service starts no new turn, and the running turns finish.
The updater waits up to ten minutes for that, and then it stops the service. A turn that a stop interrupts loses the results of its
tool calls, and Coconuts fails its task at the next start, so that it never repeats an action that may have run. The request ends by
itself after the wait, so a failed update cannot leave the service paused. A service without this support is stopped at once.
The stop also ends the background processes of the agents' turns, such as a build. After the start, each chat with such
a process that waited for its result gets a turn that names it, so the agent runs it again or tells the person.
It retains the data folder: the agents, their chats and pages, the paired phones and the credentials.
Normal updates do not require another iPhone pairing.

The updater checks the service's health on loopback.
An intentionally stopped service remains stopped.
If startup fails, the updater attempts to restore the previous source files. It never restores an older database automatically.
An update journal retains the source backup and previous service mode if the update stops midway.

An iPhone interface change ships with the Exact app. Backend changes do not install a new iPhone binary.

## Check remote use

1. Turn off Wi-Fi on the iPhone.
2. Open Coconuts and check for a fresh synchronization time.
3. Send a short task, then close the app.
4. Reopen the app and inspect the result.
5. Check that the chat still shows its messages after a backend restart.

The Mac sends encrypted notifications through Coconuts' shared relay and APNs.

## Remove Coconuts

On the Mac, follow the steps of [Remove](#remove).
Delete the iPhone app to remove the client. Coconuts does not uninstall Command Line Tools.
