# The `coconuts` command

The tool is in the app bundle: `/Applications/Coconut.app/Contents/Helpers/coconuts`, or the same path in `~/Applications`. Run it by its full path in a shell. `coconuts help` prints the list below. `coconuts help <command>` or `coconuts <command> --help` prints the forms of one command and one example.

Each command is one noun, then a verb, and the noun alone lists. The nouns are the words of the app: company, member, agent, chat, page, spend.

A word that is not a command, an unknown flag, or a wrong number of arguments prints one line on standard error and exits with 64. Nothing changes.

Each command whose result you read takes `--json`. It then prints one JSON object on standard output and nothing else. A failure prints no JSON: its line goes to standard error, and the exit status is not 0. See [JSON results](#json-results).

| Command | What it does |
|---|---|
| `coconuts status` | Prints the app version, the update settings, the last update check and error, and the state of the service, the relay, the agents and the companies. |
| `coconuts status --json` | Prints the state of the service, the relay, the agents and the companies as JSON. |
| `coconuts update` | Checks for a newer Coconut.app now and installs it. Returns when the install starts. A failure goes to standard error and exits with 1. See `references/updates.md`. |
| `coconuts update --wait` | Also waits up to 30 minutes for the end. Do not use it inside an agent turn. |
| `coconuts update --json` | Prints only the result as JSON: `outcome` (`up_to_date`, `installing`, `installed`, `failed`, `no_answer` or `timeout`), `version`, `before`, and `message`. |
| `coconuts settings [--json]` | Prints the update settings. With `--json`: `automatic_updates`. |
| `coconuts settings automatic-updates on` or `off` | Turns automatic updates on or off. |
| `coconuts settings phones on` or `off` `[--json]` | Lets the phones of the members pair with this Mac, or stops them. The service starts again. |
| `coconuts member invite <member> [<company>] [--of <member ID>] [--json]` | Makes a one-time pairing link for a phone of a member and shows it as a QR code. The person pastes the link on the pairing screen of the phone, or the camera reads the code. It needs the phones on. |
| `coconuts member pair <code> <member> [<company>] [--of <member ID>] [--json]` | Pairs the phone of a member that shows this code. It needs the phones on. See `references/pairing.md`. |
| `coconuts member [--json]` | Prints each phone member, with the member ID and the ID of each phone. |
| `coconuts member remove <phone ID or member ID> [--json]` | Removes one phone, or a member with all of its phones. |
| `coconuts company [--json]` | Prints the companies of this Mac: the name, the state, the admin, the members, the agents, and the sync error. `--json` prints the answer of the service. |
| `coconuts company create <name> [--member-name <text>] [--json]` | Makes a company. This Mac is its admin. |
| `coconuts company join [--name <text>] [--json]` | Joins a company with the invite link on standard input. Never put the link in the command. |
| `coconuts agent new <name> [--home <path>] [--json]` | Declares an agent for its agent folder. |
| `coconuts agent add <agent> [--company <name or ID>] [--json]` | Adds an agent of this Mac to the company, by its name or its ID. |
| `coconuts agent remove <agent> [--company <name or ID>] [--json]` | Removes an agent of this Mac from the company. |
| `coconuts company leave --confirm <name of the company> [--company <name or ID>] [--json]` | Leaves the company. The name after `--confirm` chooses the company; `--company <ID>` is necessary only when two companies have the same name. Without `--confirm`, it prints what a leave does and the exact command for each company, changes nothing, and exits with 0. |
| `coconuts company settings [--company <name or ID>] [--json]` | Prints what the company shows its people: each layout that a member can choose, with its tabs in their order or the one bar, the default layout, each project, and each feature, on or off. |
| `coconuts company settings set <setting> <value> [<setting> <value>]... [--company <name or ID>] [--json]` | Changes settings of the company, and the phones of its members follow. A setting is `layout.<ID> '<JSON object>'` (a new layout, or the layout with this ID as the object says: `{"name", "oneBar", "tabs"}`, where a tab is `{"kind": "page", "name", "symbol", "key"}` with the key of a page or `{"kind": "chat", "name", "symbol"}` for the chats; at most 12 tabs, in any order), `layout.<ID> remove` (its members are on the default), `layouts <ID>,<ID>...` (the order), `default <ID>` (the layout of a member who chose none), `project.<ID> '<name>'` (a project of the company, such as a business or a product of it, or its new name: a new chat may start in it, and it has its own folder `projects/<ID>` in the folder of the company; at most 20, an ID of a-z, 0-9 and -), `project.<ID> remove` (the project leaves the list; its folder and its chats stay), or `feature.<ai_spend\|group_chats\|chat_costs\|release_log> on\|off` (the AI spend on Finance, the group chats, what a reply and a chat cost, and the log of releases on the Product page, for the whole company). A refusal prints the text of the service, and nothing changes. |
| `coconuts company settings reset [--company <name or ID>] [--json]` | Puts the settings back: each feature on, no project (their folders stay), and the two layouts of a company that set none: One bar, and Default with the tabs that the company had before its first layouts (the service keeps them as `tabsBefore` of the `layout.json` of the company; layouts that were set before it kept them leave Default with the page tabs of the last default layout, and Chat last). It deletes no page, no chat and no file of a member: a member whose layout is gone is on Default. |
| `coconuts member prefs [<member>] [--company <name or ID>] [--json]` | Prints what each phone member of the company chose, so that you know what each person sees: the layout, and whether the member chose it or follows the default of the company, the text size, the notifications, the pins and how many chats have a color. No message and no title of a chat. `<member>` is a member ID or a name that one member has. |
| `coconuts member layout <member> [<layout ID>\|default] [--company <name or ID>] [--json]` | Prints the layout of one phone member. With a layout ID, places the member on that layout of the company: the company sets what its people see. The member can still choose another layout of the company in Settings, and `member prefs` says who set it (`by` is `company`). `default` takes the placement and the own choice away, so the member follows the default of the company. |
| `coconuts member views [--company <name or ID>] [--json]` | Prints who looked at the app as which member of the company, and when, the newest first. Each member of a company can see what another member sees, and each start is one line of the log. |
| `coconuts chat [--company <name or ID>] [--json]` | Prints each group chat of the company: its name, its ID, its members and its agent. It needs the phones on. With `--json`, the answer of the service: `groups`, and `people` with each phone member. |
| `coconuts chat create <name> --creator <member> --with <member>[,<member>]... [--agent <name>] [--company <name or ID>] [--json]` | Makes a group chat of phone members, as the member after `--creator` would on the phone. A member is a member ID, or a name that only one phone member of the company has. Without `--agent`, the chat has no agent. A refusal prints the text of the service, and nothing changes. |
| `coconuts chat add <chat> <member>[,<member>]... [--company <name or ID>] [--json]` | Adds phone members to a group chat. `<chat>` is the ID of the chat, or a name that only one chat has. A new member sees the older messages too. |
| `coconuts chat remove <chat> <member>[,<member>]... [--company <name or ID>] [--json]` | Removes members from a group chat: they no longer see it. When the member who made the chat goes, the member who is in it the longest takes that place. The last member is never removed: that member leaves the chat on the phone, and the chat goes with its messages. |
| `coconuts chat send <chat> --agent <agent> --text <text> \| --file <path or -> [--company <name or ID>] [--json]`, `coconuts chat send --to <member> --agent <agent> ...` | Writes a message of an agent of this Mac, outside a turn: into a group chat of that agent, or with `--to` into its direct chat with a phone member. `--file -` reads the message from standard input. The message starts no turn. No form writes a message in the name of a member: the words of a person are only theirs. |
| `coconuts agent connect-chat <agent> [--confirm] [--json]` | Lets the agent answer each member of its companies who writes to it. Without `--confirm`, it prints each change and changes nothing. |
| `coconuts agent disconnect-chat <agent> [--json]` | Takes away what `connect-chat` added. |
| `coconuts setup [--json] [--github]` | Prints where the set-up of this Mac stands and the next step. With `--json`, also the end of the set-up: `harness`, `key` (true or false, never the key), `signed_in`, `outside` (a program of the person's own answers for the agent), `model_by`, `skills`, `github` and `finish`. `--github` also asks `gh` who is signed in. See `references/set-up-a-mac.md`. |
| `coconuts setup company [--you <name>] [--company <name>] [--agent <name>] [--folder <path>] [--json]` | Makes the company of the person, with its agent and the folder of the agent. A second run is safe. |
| `coconuts skills list [--folder <agent folder>] [--json]` | Prints each skill that Coconuts ships, and whether the agent folder has it: `installed`, `missing`, `older` or `changed`. |
| `coconuts skills install [--folder <agent folder>] [--json]` | Copies the skills that Coconuts ships into `<agent folder>/skills`. It prints `copied`, `updated` or `kept` for each. It never replaces a skill that a person changed. |
| `coconuts agent status [--json]` | Prints the harness that runs the agents of this Mac, and for each harness whether it is installed and signed in. |
| `coconuts agent folder [--json]` | Writes the starter file that says who the agent is into the agent folder, when the file is not there. |
| `coconuts agent key --stdin [--json]` | Keeps the key of a model for the harness, read from standard input, in a file with mode 0600. Never give a key as an argument. Without `--stdin`, in a terminal, it asks for the key and does not show it. |
| `coconuts agent key --remove [--json]` | Removes that key. |
| `coconuts agent use <harness>` or `off` `[--json]` | Chooses the harness that runs the agents of this Mac (`mote` or `claude-code`), or turns the runner off. It starts the service again after the running turns. On a Mac where a program of the person's own answers for an agent, `agent use <harness>` and `agent key` change nothing and say so; only a person adds `--take-over`. |
| `coconuts github status [--folder <agent folder>] [--json]` | Prints the path of `gh`, the account that it is signed in as, and the repository of the work of the company. |
| `coconuts github use <owner>/<name> [--folder <agent folder>] [--json]` | Writes the repository of the work of the company into `github.json` of the agent folder. `--folder` can name only the folder of the agent of this Mac. |
| `coconuts usage record --agent <name or ID> ...` | Records the usage of one run that Coconuts did not get from the harness. See below. |
| `coconuts spend [--days <N>] [--json]` | Prints the spend of the agents of this Mac for the last N days (1 to 42, 7 by default) as JSON, with and without `--json`. See `references/spend-page.md`. |
| `coconuts spend --by hour\|day\|agent\|chat\|model\|kind\|turn [--range day\|week\|month] [--tz <minutes>] [--json]` | Prints the spend over time as a table: the total with its change against the period before, its estimate and its pace (a projection), then the hours of today (`--by hour`), the days of the last 7 or 30 days (`--by day`), or the same turns by agent, chat, model or kind of token, or the dearest turns (`--by turn`). The range is `day`, or `week` for `--by day`; `--range` alone prints the hours or the days. A day follows the clock of the Mac, or the clock `--tz` minutes east of UTC. A turn without a price is "no price", never $0. Use it to find what to change: a chat that pays mostly for cache writes, a model that is dear for its share of the turns. With `--json`, the one object of the service (`GET /v1/agents/spend`). |
| `coconuts page save --home <agent folder> --key <key> --title <title> [--format markdown\|html] [--summary <text>] --audience people --file <path or -> [--json]` | Saves a page of the Library. See below. |
| `coconuts page delete --home <agent folder> --key <key> [--json]` | Deletes the page of the key with all its versions. A key with no page changes nothing. |
| `coconuts version [--json]` | Prints the version of Coconut.app. With `--json`: `version` and `build`. |

`coconuts page read` exists, but the service refuses it: the service reads no page for an agent.

## JSON results

With `--json`, a command prints one JSON object. Read the fields below, not the lines for a person: the lines can change. A field without a value is not in the object, except where the table says `null`.

| Command with `--json` | The object |
|---|---|
| `status` | See [JSON status](#json-status). |
| `update` | `outcome`, `version`, `before`, `message`. |
| `settings`, `settings automatic-updates on\|off` | `automatic_updates`. |
| `settings phones on\|off` | `phones` (true or false), `service` (`already`: the service served the setting, nothing started again; `not_running`: the setting is written, and the service reads it when it starts; `restarted`), `messages` (the lines of the progress). |
| `company` | The answer of the service: `rooms` (each company, with `room` as its ID, `name`, `state`, `is_admin`, `members`, `bots`, `sync`), `mac_bots` (the agents of this Mac), `helper`. |
| `company create` | The answer of the service: `room`, the new company, as in `rooms`. |
| `company join` | `joined`, `already_member`, `space` (`id`, `name`). When this Mac was in the company already: `joined` false, `already_member` true, no `space`, exit 0. |
| `company settings`, `company settings set`, `company settings reset` | The answer of the service: `room`, `settings` (`layouts`, each with `id`, `name`, `oneBar` and `tabs`; `default`, the ID of a layout; `projects`, each with `id` and `name`, only when the company has one; `features`: `ai_spend`, `group_chats`, `chat_costs` and `release_log`, each true or false), `defaults` and `configured` (false while the company set no layouts). `error` says why a file that a person edited did not read. |
| `member prefs` | The answer of the service: `room`, `default` (the ID of the default layout), `layouts`, and `members`: each with `member`, `name`, `layout` (`id`, `name`, `by`), `text` (`value`, `by`), `colors` (a count), `pins`, `notifications` (`paused_until`, `agents`, `by`) and `unread` (the fields of the own file from before the layouts that nothing reads). `by` is `choice`, `default` or, for the layout, `company` (the operator placed the member, `member layout`) and `one_bar`. |
| `member layout` | As `member prefs <member>`: the one member, after the change. |
| `member views` | The answer of the service: `room`, and `views`, the newest first: each with `at`, `viewer`, `viewer_name`, `member` and `member_name`. |
| `company leave` | With `--confirm`: `left` true, `space` (`id`, `name`). Without: `left` false, `effects` (what a leave does), `commands` (for each company: `space`, and the `command` that leaves it). |
| `member` | `members`: each phone member with its phones. |
| `member invite` | `link`, `png`, `expires`. It does not wait for the phone. |
| `member pair` | `paired` true, `member` (the name that you gave). It waits for the phone and prints no progress. |
| `member remove` | What the removal took away. |
| `agent status` | `harness` (`null` when the runner is off), `setting`, `default`, `homes`, `harnesses`. |
| `agent new` | The answer of the service: `bot`, the new agent (`id`, `name`, `home`). |
| `agent add`, `agent remove` | `agent` (`id`, `name`), `space` (`id`, `name`), `in_space` (whether the agent is in the company now), `changed` (false when it was so already). |
| `agent connect-chat`, `agent disconnect-chat` | `agent` (`id`, `name`), `connected` (whether the agent answers in its chats now), `changed`. For `connect-chat` without `--confirm`: nothing changed, and `command` is the command that makes the change. |
| `agent folder` | `file` (the path of the starter file), `made` (false when the file was there). |
| `agent key --stdin`, `agent key --remove` | `harness`, `key` (true or false: whether the harness has a key now, never the key), `changed`. |
| `agent use` | `harness` (the name, or `null` for off), `messages` (the lines of the runner and of the restart of the service). |
| `chat`, `chat create` | The answer of the service: `groups` and `people`, or `group`. |
| `chat add`, `chat remove` | The answer of the service: `group`, the chat after the change, and `added` and `removed`, the member IDs that came and went. |
| `chat send` | The answer of the service: `sent` (true), `agent` (its name), and `group` with `name` for a group chat or `member` for a direct chat. |
| `setup` | The facts of the set-up. |
| `setup company` | `space` (`id`, `name`), `agent` (its name), `folder`, `chat` (whether the chat of the agent is on), `made` (the steps that this run did, of `space`, `agent`, `add`, `chat`). |
| `skills list`, `skills install` | A JSON list, not an object, as before: one object for each skill, with `name`, `state` and `reason`. |
| `github status` | `gh`, `login`, `repository`, `ready`, `asked`. A field with no value is `null`. |
| `github use` | `repository`, `file` (the path of `github.json`). |
| `usage record` | The answer of the service: `recorded`, `name`. |
| `spend`, `page read` | The answer of the service. These two print JSON with and without `--json`. |
| `spend --by`, `spend --range` | The answer of the service: `range`, `bucket`, `utc_offset_minutes`, `start`, `end`, `now`, `total` (`cost_usd`, `known_usd`, `estimated_usd`, `turns`, `tokens`, `no_price_turns`, `no_price_tokens`, `before_usd`, `before_to_now_usd`, `change`, `pace`), `buckets`, `agents`, `chats`, `chat_count`, `models`, `kinds`, `work`, `turns`. A chat of a member has `member_name` and no title. |
| `page save`, `page delete` | The answer of the service: `status`, and for a save `version` and `notes`. |
| `version` | `version`, `build`. |

`confine`, `help`, `install-source` and `service` take no `--json`: they have no result to read.

## Earlier names

Each earlier name still works, with the same words after it. The help does not list them. Use the new names.

| Earlier | Now |
|---|---|
| `coconut` | `coconuts` (two names of one tool) |
| `space`, `space create`, `space join`, `space leave`, `space settings` | `company`, `company create`, `company join`, `company leave`, `company settings` |
| `setup space`, with `--space <name>` | `setup company`, with `--company <name>` |
| `team`, `team create`, `team join`, `team leave` | `company`, `company create`, `company join`, `company leave` |
| `team new-agent`, `team add-agent`, `team remove-agent` | `agent new`, `agent add`, `agent remove` |
| `team connect-chat`, `team disconnect-chat` | `agent connect-chat`, `agent disconnect-chat` |
| `--space <name or ID>`, `--team <name or ID>` | `--company <name or ID>` |
| `phones`, `phones remove <ID>` | `member`, `member remove <ID>` |
| `pair <code> <name>` | `member pair <code> <name>` |
| `pair-link <name>` | `member invite <name>` |
| `usage read` | `spend` |
| `settings team-phones on` or `off` | `settings phones on` or `off` |
| `page save --audience team` | `page save --audience people` |

`coconuts space` prints `Space:` as the first word of each company and `coconuts team` prints `Team:`, as before. `coconuts company` prints `Company:`.

The JSON of `--json` did not change with the names: a company is still `space` (`id`, `name`), `in_space`, `room` and `rooms`, and a step of the set-up is still `space`. A script that reads them still works.

The app and its login items use these commands. Do not run them yourself:

- `coconuts install-source` installs the source that the app carries. The app runs it after each update.
- `coconuts service` runs the service. While the phones are on, the service runs the relay sidecar as its child.

## Usage of a helper run

The harness reports the usage of each turn to Coconuts. A run that a script of an agent starts is not in that report, so the Spend page misses it. At the end of such a run, the script records it with `coconuts usage record`:

- `--agent <name or ID> --harness <name> --model <ID> --input <N> --output <N> --cache-read <N> --cache-write <N> --started <Unix seconds> --ended <Unix seconds> --run <ID of the run>`. `--provider`, `--reasoning` and `--session` are optional.
- `--agent <name or ID> --from-mote-session <session .jsonl>` reads the numbers from the session file of that harness.

The command writes one row under the agent, priced as any turn, with the starter `system`. The same `--run` a second time changes nothing. Times are Unix seconds, not milliseconds. `coconuts company --json`, field `mac_bots`, lists the agents of this Mac. The report counts each run as one turn.

## Pages

An agent saves its pages with `coconuts page save`. The command reads the address and the token of the service itself and never prints the token, so never read the bridge file yourself.

- `--home` is the absolute path of your agent folder: the folder names the agent. It is the folder that the operator declared with `coconuts agent new --home`.
- `--file -` reads the content from standard input. `--format` is `markdown` when you do not give it.
- Each save needs `--audience people`. `--audience team` is the earlier form and still works. The JSON of `page read` still says `team`.
- A save changes nothing only when the content, the title, the format and the summary are all equal. So give again the title and the summary that you want to keep.
- Check `--key` before each save: the same key replaces the page.

The rules of `references/pages.md` hold.

## JSON status

`coconuts status --json` prints these fields:

| Field | Values |
|---|---|
| `install` | The install folder. |
| `service` | `running`, `starting`, `stopped`, or `not_installed`. |
| `relay` | `connected`, `connecting`, `starting`, `offline`, `stopped`, or `not_installed`. |
| `helper` | True when the team helper of the app is there. |
| `bots` | The names of the agents of this Mac. |
| `team_chats` | The chat state of each agent. |
| `teams` | The companies of this Mac. |
| `team_error` | Why the service gave no companies. Only when `teams` is missing. |

The fields `teams`, `team_chats`, `team_error` and `bots` keep their earlier names, so that a script that reads them still works. The lines of `coconuts status` for a person say `Company:`, `Companies:` and `Chat of <agent>:`.

## Setup and removal

- `Coconut.app --set-up` sets up Coconuts without a click. The install script opens the app with it. Coconut.app has no window: a person who opens it sees one alert, which offers **Set Up** on a Mac without Coconuts.
- `Uninstall Coconut.command` in the install folder removes Coconuts' data. Run it only when the person asks.
