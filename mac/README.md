# Coconut.app

Coconut.app runs the Coconuts service of the companies of a Mac. It has one window, for the set-up, and no Dock icon and no menu (`LSUIElement`). At rest it shows nothing. It has two login items: the app itself and one LaunchAgent. The `coconut` tool in `Contents/Helpers` is its interface for an agent. The Exact app (`exact/`) is the client.

This package (`mac/Package.swift`) has the app (`mac/Sources/CoconutApp`), `CoconutKit` and the `coconut` tool. The app registers the login items, installs the source that it carries, and runs Sparkle. A person who opens the app from Finder or the Dock sees the setup window. See [The setup window](#the-setup-window).

- The app (`SMAppService.mainApp`) opens at login. Then Sparkle, which runs in the app, checks for updates after a restart of the Mac.
- `com.acme.coconuts.login.service` runs `coconuts service`. The tool finds a Python 3.11 or later and starts `host.py serve` from the install folder. While the phones of the members are on, the service runs the bundled relay sidecar as its child.

The install folder is `~/Coconut`. The app and its login items read another folder from the app's preferences:

```sh
defaults write com.acme.coconuts.mac InstallDirectory /path/to/folder
```

`COCONUT_INSTALL_DIR` changes the folder for one `coconut` command in Terminal. The folder must be inside the home folder.
The app does not register its login items while the LaunchAgent of `host.py install-service` or `tunnel.py install` exists.
Each launch registers a login item that is missing. A login item that waits for approval waits in System Settings → General → Login Items. A set-up that waits for it writes the command to run again as the last update error, which `coconuts status` prints. To stop Coconuts, turn it off in the same place.

## Install and update

The app carries the Coconuts source: `Contents/Resources/coconut-source.tar.gz`, its package ID, and `scripts/deploy.py`.
`coconuts install-source` installs that source with `deploy.py receive`.

- `Coconut.app --set-up` registers the two login items, then installs the source. The service tool waits until the source exists, and the install starts it.
- At each start, the app runs `coconuts install-source --if-needed`. After an update of the app, the new source goes in at once.
- An update lets the running turns finish first, for up to ten minutes (`host.drain_for_update`). Then `host.py` writes `.runtime/host/update-hold` and stops the service. The service gets two minutes to stop its agent runner and its workers. Then it gets SIGKILL, and `host.py` stops the child processes that remain. `deploy.py` uses the `host.py` of the new source for this stop, so a fix to the stop also stops the service of an older source. launchd starts the tool again, and the tool waits while the hold lasts. After the source changes, the hold goes away, the service starts, and `deploy.py` checks its health on the main listener. A failed check restores the earlier source. `deploy.py` adds the output of each run, with the traceback of a failure, to `.runtime/host/logs/install-source.log`.
- The hold ends after 30 minutes, also when an update stops halfway.
- `coconuts settings phones on` runs `scripts/tunnel.py route` with the sidecar of the app (`COCONUT_SIDECAR`). It registers a relay route once. It compiles nothing.
- The service uses the team helper of the app (`Contents/Helpers/team-helper`), which `coconuts service` and `coconuts update` name in `COCONUT_TEAM_HELPER`. So `scripts/team.py build` in an update compiles nothing. See [team log](../docs/team-log.md#mac).
- While a LaunchAgent of an earlier install exists, the app registers no login item.
- For one release, `coconuts service` also sets `COCONUT_MODE=team`. A backend before 2026-12-07 starts the full service without it. A new app runs the old backend until `install-source` ends.

An update builds the notification helper only while the phones are on. That build needs the Command Line Tools. Without them, the update goes on, and the phones get no notifications.

`coconuts status` shows the state of the service, the relay, the agents and the companies. The phone of a member shows a one-time code in a message for the harness. With that code, this command seals a new setup for the phone, sends it through the relay, and waits until the phone pairs. It prints one plain line for each step. `docs/relay-transport.md`, "Pairing code from the iPhone", describes the protocol.

```sh
/Applications/Coconut.app/Contents/Helpers/coconuts member pair <code> <member>
```

## The setup window

The window (`mac/Sources/CoconutApp/SetupView.swift`) takes a person from a new Mac to a paired iPhone. It has three steps, and each step shows what waits, what runs, what is done, and what failed with one button that fixes it.

1. **Install Coconuts**: Python (with a button to its download page and a second check), the login items (with a button that opens Login Items in System Settings), the copy of the source to the install folder, and the start of the service. It is the work of `--set-up`.
2. **Your company**: one form with your name, the name of the company and the name of the agent. The folder of the agent is `~/coconuts/<company>`, in lower case with hyphens (`~/coconuts/ada-s-company`). A Mac that has the earlier folder, `~/Coconut Spaces/<company>`, keeps it. One button makes the company, declares the agent for the folder, adds the agent to the company and connects its chat (`SpaceSetup.run`). A step that is done already is skipped, so a second try is safe.
3. **Pair your iPhone**: a QR code that opens the page of the iPhone app, then the pairing code of `coconuts member invite` as a QR code. The window turns the phones on, waits until the iPhone pairs, and shows a new code when one ends.

After the set-up, the window shows the company, the agent and the paired iPhones, with **Pair Another iPhone**. It also says what is not there yet: the note "No one answers your chats yet" shows until the runner of Coconuts has a harness that can answer (mote with its key, or Claude Code), or an outside adapter answers.

The row **Finish the set-up with Claude Code** does the rest, on a Mac with an agent:

- With the `claude` command on the Mac, **Start** opens Terminal with Claude Code and one message: read the guide `skills/coconut/references/set-up-a-mac.md` of the install folder, and do it from its first step to its last. The guide makes the agent folder ready, copies the skills, asks one question about the model, and sets up GitHub. Each step is a command of the `coconut` tool (below).
- The window writes a `.command` file into `<data>/setup-guide/` (mode 0700) and opens it, as a double click does. That needs no permission of macOS; a script that drives Terminal (`osascript`) needs the permission to control another app. Claude Code starts in that folder, not in the agent folder: it reads the rules and the settings of the folder where it starts, and the agent writes its own folder. `--setting-sources user` leaves out the settings of a project. It gets no folder to write in. `--allowedTools` names only the commands of the guide, each as written (`SetupGuide.commands`: `setup --json`, `setup --json --github`, `setup company` without a word after it (and `setup space`, its earlier name), `skills install`, `skills list`, `agent folder`, `agent status`, `agent key --stdin`, `agent use claude-code`, `github status`, `github use <owner>/<name>`), and the read of the skills of the install. Claude Code asks the person before each other command, also before another command of the tool such as `confine`, and before the line that pipes the clipboard into `agent key --stdin`. The rules follow the documented form of the permission rules; nobody checked them in a real session yet.
- On a Mac where a program of your own answers for the agent (an outside adapter), **Agent folder** and **Model key** are done by that program: the guide skips both, and `coconuts agent use`, `agent key` and `agent folder` change nothing there. `use` and `key` also change nothing while Coconuts has no record of the answerers that it can read and an agent has its chat on. `--take-over` is the word of a person for `use` and `key`.
- The row shows four parts, read from the Mac every two seconds with the rest of the set-up (`SetupStatus`, the facts of `coconuts setup --json`): **Agent folder**, **Skills**, **Model key**, **GitHub**. The account of `gh` is asked every ten seconds while Claude Code runs, else once a minute, because that asks GitHub. While Claude Code runs (the process ID and its start time in `<data>/setup-guide/pid`), the first part that is not done shows a spinner. When it ended before the end, the button is **Start Again**: each step of the guide is safe to run twice.
- Without the `claude` command, the row says so, with **Get Claude Code** (the install page) and **Check Again**.
- The same set-up runs with no window: give the guide to an agent in a terminal.

- The window opens when a person opens the app: on a Mac without Coconuts at the first launch, and at each later open from Finder or the Dock. It never opens at a launch at login, by Sparkle or by `open -g`.
- Nothing stores how far the set-up is. Each open reads it from the Mac (`SetupStatus`): not installed, no company, no paired iPhone, or complete.
- Each step is a function of CoconutKit (`mac/Sources/CoconutKit/Setup.swift`), and the `coconut` tool runs the same functions, so an agent does the same set-up in a terminal:

```sh
open -g /Applications/Coconut.app --args --set-up   # step 1
coconuts setup                                       # where the set-up stands, and the next step
coconuts setup company --you "Ada Lovelace"          # step 2
coconuts settings phones on                     # step 3
coconuts member invite "Ada Lovelace"
coconuts agent folder                                # the end of the set-up: the starter file that says who the agent is
coconuts skills install                              # the skills of Coconuts, into the agent folder
pbpaste | coconuts agent key --stdin                 # the key of a model, from standard input, never as an argument
coconuts agent use claude-code                       # or: answer with the Claude Code of this Mac
coconuts github status                               # gh, its account, the repository
coconuts github use ada/engine                       # the repository of the work of the company, into github.json
```

`coconuts setup` prints these lines, in this order. A line that needs an action ends with `Run: <command>`. `--json` prints the same facts.

```
Python: /opt/homebrew/bin/python3
Coconuts: installed in /Users/<you>/Coconut
Service: running
Company: Ada’s company
Agent: Coconuts (/Users/<you>/coconuts/ada-s-company)
Chat of the agent: on
Agent runner: not connected. Nothing answers a chat yet.
Phones: on
Paired phones: 1
Claude Code is on this Mac: /Users/<you>/.local/bin/claude
Agent folder: ready
Skills: 1 of 1 installed
Model: mote has its key
GitHub: repository ada/engine. For gh and its account, run: coconuts github status
Guide: /Users/<you>/Coconut/skills/coconut/references/set-up-a-mac.md
Next step: none
```

The five lines from `Agent folder` to `Guide` show only on a Mac with an agent. In the JSON they are `harness`, `harness_installed`, `key` (true, false, or null for a harness that takes no key; never the key), `signed_in` (for Claude Code: what `claude auth status` said in the last minute), `outside` (true when a program of your own answers for the agent), `model_by` (`key`, `login`, `outside` or null), `persona` (the file of the agent folder that says who the agent is), `skills`, `github` (`gh`, `login`, `repository`, `ready`, `asked`), `guide`, `answers`, and `finish` with one true or false for each of `agent_folder`, `skills`, `model` and `github`. `coconuts setup` asks `gh` only with `--github`: without it, `github.ready` and `finish.github` are null, and the line says to run `coconuts github status`. Claude Code that is signed out is not a model: `finish.model` is false, and the line says what to run. They are no step of `Next step`.

- `coconuts skills install` copies each skill of the install folder into `<agent folder>/skills/`. It keeps a record of what it copied (`skills/.coconut-skills.json`): a copy that nobody changed gets the newer skill of an update (`updated`), a copy that a person changed stays (`kept`), and so does each hidden file. `coconuts skills list` changes nothing.
- `coconuts agent folder` writes the starter file (`skills/coconut/references/starter-persona.md`, with the names of the agent, the company and the person) under the name that the runner gives, only when no file is there, and never through a link.
- `coconuts agent key --stdin` gives the key to the runner (`python -m coconut.runner key`), which writes it for its harness: for mote, `<data>/mote/mote.env` with mode 0600. No output and no log has the key. `--remove` removes it. `coconuts agent use <harness>` writes the setting and, when the login item runs the service, starts the service again after its running turns. `coconuts agent status` prints `python -m coconut.runner status`.
- `coconuts github status` asks `gh api user` who is signed in. Coconuts signs nobody in and reads no token. `coconuts github use <owner>/<name>` writes `<agent folder>/github.json`, only in the folder of the agent of this Mac: with `--folder` and another folder it changes nothing. The inbox of the phone needs nothing on the Mac; the phone hands its GitHub token to the paired Mac only for the notices of new items ([issues](../docs/issues.md), "Notices on the phone").

`Next step` is `install`, `company`, `joining`, `phone`, `none` or `unknown`. `--json` keeps the names of before: the company is in `space`, and `next_step` says `space` for `company`. Only an active company counts: a company that is removed or gone is no company, and a join that still runs gives `joining`. A company of which this Mac is the admin, with no agent at all, gives `company`: a set-up stopped there, and the line of the agent names the command that goes on with it. When another Mac runs the agent of the company, the set-up is complete, and the line of the agent names that agent and the member whose Mac runs it. A chat that is off is a choice and no step: the line of the chat says `off` with the command that turns it on, and the window shows it on its last page with a Turn On button, which runs the same `scripts/team_chat.py connect --confirm`. On a Mac with no agent, the lines of the chat and of the agent runner say `none`, with the reason. When the service does not answer, the lines of the company, the agent, the chat and the agent runner say `unknown`, `Next step` is `unknown`, and the tool ends with status 1 and the reason on the standard error. A Mac that is a member of another person's company, with no agent of its own, is complete: `Next step` is `none`, and the line of the agent names `coconuts setup company` as a choice.

`coconuts setup company` prints one line for each of its four steps, for example `This Mac made Ada’s company.` or `Ada’s company is already on this Mac.` It never takes a thing that you did not make with it:

- It uses a company again only when the company is active, has exactly this name, and this Mac is its admin. Else it makes a new company, also on a Mac that is a member of another company. One more case: before 2026-12-13 the suggested name was `<first name>’s space`. A run with the suggested names of today (no `--company`, no `--folder`) goes on with the company that this Mac made under that name, in its folder, and makes no second one.
- It uses an agent again only when the agent has this folder. An agent with the same name for another folder stops the command before any change.
- It turns the chat on only for an agent that this run declared. For an agent that was there with its chat off, it leaves the chat off and prints the command that turns it on.

### Preview

To work on the window without a change to the Coconuts of the Mac, run the binary of a local build with `--preview`:

```sh
build/mac/Coconut.app/Contents/MacOS/Coconut --preview ~/coconut-preview
build/mac/Coconut.app/Contents/MacOS/Coconut --preview-fixture phone:link --preview-appearance dark
```

- `--preview <folder>` uses a folder inside the home folder that does not exist yet, is empty, or has the mark of a preview (`<folder>/.runtime/preview`, which the app writes first). It refuses each other folder, so it never runs on an install or on the data of a service. It resolves `..` and symbolic links, and compares the paths without case. The app registers no login item, starts no Sparkle and writes no preference. It installs the source into the folder once (`COCONUT_PREVIEW=1` keeps `deploy.py` from any start or stop of a service), and runs the service as its own child on two free ports (`COCONUT_PORT` and `COCONUT_TUNNEL_PORT` of `scripts/host.py`). `host.py` refuses a value that is not a port, and the app and the tool pass these variables on only for a folder with the mark. The service stops when the app quits. The folder of the agent goes into `<folder>/.runtime/preview-home`.
- `--preview-relay http://127.0.0.1:<port>` makes the company and the route of the phones on a relay on this Mac (`npx wrangler dev` in `relay/`). Without it, a preview uses the relay of Coconuts, which limits the new companies of one network. One rule holds for a folder with the mark of a preview (`PreviewRequest.checkRelay`): work that contacts a relay runs only with a relay on this Mac. Without `--preview-relay`, the window still installs and draws fixtures, and its company and iPhone steps refuse with one sentence. `coconuts setup company` and `coconuts company create` need `--relay http://127.0.0.1:<port>`; `coconuts settings phones on`, `coconuts company join` and a `coconuts member pair` to another relay refuse. A folder whose `tunnel/route.json` names another relay refuses too.
- `--preview-fixture <step>[:<state>]` draws one step in one state with made-up facts and no service. The fixtures are in `SetupFixtures.swift`: `install`, `install:python`, `install:login`, `install:working`, `install:failed`, `install:unread`, `install:noanswer`, `space`, `space:working`, `space:failed`, `space:chat`, `space:joining`, `done:other`, `done:chat`, `phone`, `phone:working`, `phone:link`, `phone:paired`, `phone:failed`, `done`, `done:claude`, `done:running`, `done:stopped`, `done:finished`, `done:harness`, `done:outside`, `done:signedout`, `done:member`.
- `--preview-appearance light|dark` sets the appearance. `--preview-snapshot <file>.png` writes a picture of a fixture and quits. With a folder, it writes the picture at each `kill -USR1` of the app. It never writes over a file that exists: it prints one line and writes nothing.
- `--preview-auto` presses the main button of each step by itself, so the whole set-up of a preview runs with no click. On the last page it presses **Start** once. For a test, put a stand-in `claude` first on the PATH of the login shell of a scratch `HOME`: the window starts the `claude` that it finds.

Do not open a local build of the company of a Mac with `open` or from Finder on that Mac: without `--preview`, it is the app of that Mac, with the same preferences and login items. A build of the example company, which a clone without a company file makes, prints one line and quits without `--preview`.

## Build

```sh
python3 scripts/mac_app.py build
```

The build makes the app and the tool with `swift build` in `mac/.build`, and writes `build/mac/Coconut.app` with an ad-hoc signature. SwiftPM downloads Sparkle into `mac/.build/artifacts`. It needs macOS 15 or later.

## Updates

Coconut.app updates itself with Sparkle 2.10.0. The feed is `https://coconuts-updates.acme.example/mac/appcast.xml`.
The feed and `SUPublicEDKey`, the key that signs each archive, come from the company file (`updates.url` and `mac.sparkle_public_key`, [docs/company.md](../docs/company.md)). Each host, id and label on this page is the one of the example company: `scripts/mac_app.py` builds the app with the values of the company file, and a build of the example company runs only as a preview.

- **Automatic updates** is on by default. Then the app checks the feed every hour, the shortest interval that Sparkle allows, and installs an update without a question. The setting is Sparkle's `SUEnableAutomaticChecks` and `SUAutomaticallyUpdate`. Info.plist sets both, so Sparkle never asks at the first start, and a Mac that nobody watches never waits on a dialog.
- The feed has one channel. Its items have no `sparkle:channel`, so every app sees every build, and Sparkle takes the newest one.
- Sparkle replaces only the app. The service runs from `~/Coconut`, so it keeps running. After the relaunch, the new app runs `coconuts install-source --if-needed`, which lets the running turns finish before it changes the service.

An agent manages the updates with the `coconuts` tool (`/Applications/Coconut.app/Contents/Helpers/coconuts`). The output is plain text:

```sh
coconuts status                              # version, automatic updates, last check, last error, service
coconuts update                              # check now, start the install of a newer build (--wait: wait for the end)
coconuts settings automatic-updates on|off
```

`coconuts update` installs a newer build also when automatic updates are off. It asks the app, and opens the app when it does not run.
It returns when the install starts, because the service update waits for all running agent turns, also the one that ran the command. `coconuts status` then shows "installing", and "installed" when the service runs the new version. `--wait` waits for the end; use it only outside an agent turn.

The Worker `coconut-updates` (`updates/`) serves the feed. See `updates/README.md`.

## Release

The release agent starts `.github/workflows/mac-release.yml` twice a day. It runs these steps in the GitHub environment `mac-release`.

The version is the day of the build in UTC, as `2026.12.9`, like the iPhone app. The build number is the commit count of `main`. A release does these steps:

1. It checks that `SPARKLE_ED_PRIVATE_KEY` belongs to `SUPublicEDKey`.
2. It imports the Developer ID Application identity into a temporary keychain.
3. It builds the app and signs each part with the hardened runtime and a timestamp.
4. It sends the app to the notary service with `notarytool` and an App Store Connect API key, and staples the ticket.
5. It makes `Coconut-<version>-<build>.zip` and signs it with Sparkle's `sign_update`. An archive over 25 MiB stops the release. The feed publishes it with the start of its SHA-256 in the name, so each file has its own URL.
6. `scripts/mac_feed.py publish` builds the feed: the new archive, plus the newest five archives from the live feed. The archives that the earlier feed named stay for one more release, for clients with a cached appcast.
7. It deploys the Worker `coconut-updates` with Wrangler and checks that the live feed has the new build.

A release needs `MAC_DEVELOPER_ID_P12`, `MAC_DEVELOPER_ID_P12_PASSWORD`,
`ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8`, `SPARKLE_ED_PRIVATE_KEY` and `CLOUDFLARE_API_TOKEN`.

A local build has an ad-hoc signature without the hardened runtime: library validation refuses an ad-hoc Sparkle.framework.
