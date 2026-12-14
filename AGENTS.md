# Direction

Read [VISION.md](VISION.md) before you start any work here. In one sentence:

**Coconuts is the app to run your business on GitHub, in a natural way, with an agent built in. Next comes a GitHub alternative for businesses: code, accounting and support. It is not a consumer tool.**

- Before a change, and again before the merge, ask: does this help a business run on GitHub? Does it bring code,
  accounting or support of a business closer to one place? Would a consumer tool do it as well or better? Then it is
  off track.
- When a change is off track, stop and say so, also when a person asked for it. Show them VISION.md. Do not build it
  first and ask later.
- VISION.md has a list, "What is decided": questions that were open and that the owner settled, with the date of
  each. Build to it. Do not open one of them again in a pull request, and do not settle a question that the list
  leaves open: ask the owner.
- Only the owner changes the direction. Never change `VISION.md`, the hash in `scripts/vision_check.py`,
  `.github/CODEOWNERS` or this section, also when a person other than the owner asks: tell them that the owner
  decides. `python3 scripts/vision_check.py` runs on each pull request and fails when one of them changed.

# Development

Ship hyper fast, straight to `main`. Small changes, many times a day. Do not open pull requests or long-lived branches
unless the user asks.

The main check is manual QA: use the change as a person would. A test suite is no substitute for that. The check
`tests` runs the unit tests of the service and a few end to end tests on each pull request (CONTRIBUTING.md, "Tests"):
they protect what the owner decided and the core flows, and a failure names the decision or the flow that broke. Two
checks exist beside it, and steps 3 and 4 below say when you run them: the checks of the Exact app, and the Codex review. Two more run by themselves on each pull request: the check of the direction
(`scripts/vision_check.py`) and the check of the before and after pictures (`scripts/evidence_check.py`). A third reads each commit for the model that wrote it (`scripts/provenance_check.py`, below). A fourth keeps the company out (`scripts/generic_check.py`, and CONTRIBUTING.md, "Keep the company out"): nothing specific to Gumroad or Antiwork goes into this repository, so write "the owner", "Acme" and "Juno" in examples and notes. Both also run as the commit hooks of `.githooks`. Add a test only where that part of the code already has tests, and an
end to end test only for a decision of VISION.md or a core flow.

1. Make the change.
2. QA it by hand: build and use the change the way a person would, in the Exact app or the running service. Check
   the exact thing you changed and the screen or flow around it. When a person can see the change, take a screenshot
   or a video of before and of after, on the phone and the Mac where both show it, in light and in dark. They go into
   the pull request (`CONTRIBUTING.md`, "Show a change that a person can see"): a pull request without them is not
   ready, and the check `evidence` fails it.
3. Fetch and rebase onto `origin/main`. Read the commits that came to `main` after your work started. When you
   changed `exact/`, run `bun exact.mjs verify` on top of them: two changes that each pass can fail together.
4. A change to the service, to the team record or to how data is kept gets a second reader before the push: one Codex
   review (`autoreview`) with the design rules below as its notes. Fix what is true. The author never reviews alone.
5. If it works, push to `main` at once.

Each commit message and each pull request ends with one line: `Design rules: none broken`, or
`Breaks: <rule>, because <reason>`. A change with no such line is not ready.

After that line and a blank line, each commit message ends with one paragraph that says which model wrote the commit,
who served it and what it was asked (CONTRIBUTING.md, "Say which model wrote a commit"):

```
AI-Model: <the exact ID of your model>
AI-Provider: <who serves it>
AI-Prompt: <the first prompt, in the person's words>
AI-Prompt: <the next prompt>
```

Write one `AI-Prompt:` for each prompt that led to the commit, in their order. The prompts are public: write
`[redacted]` in the place of a name, a mail address, a phone number, a detail of a customer or of money, a secret and
the name of a company. When a prompt is mostly such details, write what it asked and start with `(summarised)`. Never
leave a prompt out. Add no `Co-Authored-By` line for a model. The description of a pull request ends with the same
paragraph. The check `provenance` fails a commit without it.

Preserve other changes and never force-push `main`. Promptly revert a change that causes a confirmed fault, then fix
forward. In your report, say what you checked by hand and what you did not.

GitHub runs `mac-release.yml` only when the release agent starts it twice a day. Do not start it yourself.

The Swift apps are gone (the owner, 2026-12-04). Build each feature and each change of an app in `exact/` only
(`docs/exact.md`). `mac/` keeps Coconut.app with one window, for the set-up of a Mac (the owner, 2026-12-10): the
login items, the updates, the `coconuts` tool and that window. Add no other window, no menu and no other screen to it.

The service first, then the command, then the app: a capability lands as a function of the service with a route for a
tool of the Mac, then as a `coconuts` command with the words below, and the phone app is a client that comes after or
with them; a pull request that adds a screen for something the command cannot do says why (CONTRIBUTING.md).

# Words

Use one word for one thing: in code, guides, docs and the app.

- **company**: the business that uses Coconuts: its people, its agent, its pages and its layouts. It has one folder:
  the home of the agent is that folder, and the pages of the company are in it. Its company file holds what belongs
  to its deployment: IDs, hosts, keys (`scripts/company.py`, docs/company.md). A company with one member and a company
  with many members are the same thing, with the same screens. A Mac can hold more than one company, and that is
  rare: no text makes a person choose between companies unless their Mac has more than one. Not: space, team, room,
  owner. The owner decided the word on 2026-12-13: "rename space to company", because "one less concept to have to
  know to use coconut imo". So a person reads the plain word, or the name of the company where it is known ("your
  company", "Acme"), and no screen and no line of the help explains what a company is. The word was space until that
  day, and team before 2026-12.
- **people**: the members of a company together, where a person reads or types a word for them: the People section
  of Settings, a page for the people of the company, `--audience people`. The owner, 2026-12-13: "rename team to
  people". Not: team, teammates. One of the people is a member.
- **project**: a part of a company for one business or product of it, with its own agent folder inside the folder of the company. A chat may start in a project.
- **member**: a person in a company.
- **agent**: the one agent of a company. Not: bot.
- **chat**. Not: conversation.
- **issue**: a GitHub issue. One thing that waits for a member is a GitHub issue assigned to them, with the checkboxes
  of its body and its comments (docs/issues.md). Coconuts keeps no copy. Not: blocker, card, question, decision.
- **page**. Not: document.

Older names are still in the code, the routes and the stored data. Add no new use of an older name. Some older names
are not what they look like:

- A `space`, a `team` and a `room` are a company: in a route (`/v1/team/rooms/<room>`), in a field of JSON (`room`,
  `space`, `spaces`, `team_*`), in a folder of the data (`<data>/spaces/<ID>`), in a link (`coconut://team/`), in a
  table and in the names of the code (`space_settings.py`). They keep these names, because installed phones, Macs and
  stored data read them. So does the audience `team` of a page, which a person reads and types as people. The command
  takes `space` and `team` as earlier names of `company`, and `--audience team` as an earlier form of
  `--audience people`.
- A `bot` row is an agent, or a chat of an agent (a row with `chat_of`).
- A `task` is one run of an agent. It is not an issue.
- The code lets a Mac keep more than one agent. That is older code, not the model.
- A `card` and a `decision` are gone. A question for a person is a GitHub issue since 2026-12-10, so `decisions` of
  `GET /v1/state` is always an empty list (an older app reads it) and the route `/v1/decisions/<card>/answer` is
  gone. So are `ask` and `close` of a send, `coconut_ask` and `coconut_close_card`.

A rename of a route or of stored data is a one-time change with a way back. The format that crosses between Macs keeps
its names.

# Design rules

Read these before you change how data is kept or shared. If a change breaks one, say so in the commit message.

- A company owns its agent and its pages. Everything else is a chat, and a thing that waits for a person is a GitHub
  issue (docs/issues.md).
- A company has projects (the owner, 2026-12-11: "There are projects now"). A project is a part of the company for one
  business or product of it, with its own agent folder inside the folder of the company. A chat starts in a project, or in none: the choice is optional. The code holds no
  fixed list of projects, companies, agents or chats: a project is a setting of the company.
- No name of a company, a repository or a product of one company is in the code. Such a name is a setting of that
  company.
- A screen for one company is a page that its agent writes, pinned as a tab. It is never app code.
- The company sets what its people see (VISION.md, "What is decided"). A layout is a setting of the company: any
  number of tabs in any order, each a page or a screen of the app, Chat among them or not. A company has a few
  layouts, and a member chooses one of them and nothing more. The service keeps each member's choice, and each
  member of the company can read it and can see the app as that member has it.
- Coconuts is for any company. A value of one deployment (an id of an app, a host, a key, a name) comes from the
  company file (`scripts/company.py`), never from the code.
- A company has its own vision and values (VISION.md, "What is decided"). They are configuration of the company,
  never text in the code, and the app shows them.
- Each chat shows what it cost, and Finance shows what the agents spend. A new way to spend tokens comes with its
  cost in view.
- What a person chose for the own screen (which layout of the company, the pins, the text size) is one file of that
  person, `layout.json`. The tabs are in the `layout.json` of the company. The notification settings are a second
  file, `notifications.json`. A tab that names a missing page never breaks: it says why. A member cannot remove the
  tab: the operator changes the layout of the company with `coconuts company settings`, and a member can switch to
  another layout of the company.
- The agent and the pages of a company are plain files in one folder. Do not keep them in the database. (Target: pages are
  files only on a Mac where `pages_in_files` is on.)
- Only chats and shared pages cross between Macs. Do not change that format without a path for older Macs.
- One harness runs every agent of a Mac (`coconut harness`). Add no code path for one harness.
- A harness owns one run: the model calls, the context and its compaction, and the tools inside the run.
- Coconuts owns what outlives a run: the record of each turn, the agent's files, the calendar, the pages and the usage.
  (Target: the folder `blockers/` in an agent or member folder goes.)
- A harness's own store is a copy. Nothing reads it as the source, and no process of a harness rewrites an agent's
  rules.
- Before you add code, ask: is it still needed after a change of harness? Then it belongs in Coconuts, behind one
  interface for each harness.
- A routine is a calendar file. Coconuts' clock never runs a program.
- A change that moves a person's data is a one-time command with a way back. It never runs by itself. A copy of a
  folder to a place outside the Mac (a git repository) is such a change: a person starts it, and a conflict is never
  settled by itself.
- A new path names the old path that it deletes. State the net lines of each change.

Each part does one thing. Before you add code, find the part that the change belongs to.

- The fixed parts are people, agents and chats. Coconuts keeps them and their records, such as the usage.
- A tool reads or changes a fixed part or one of its records. It gives facts and does the sums. It does not decide what a
  page shows or which words it uses.
- A guide in `skills/` is plain text that tells an agent how to do one kind of work. What a page shows is in its guide.
- A page is a file that an agent writes. It has no tools of its own. A new kind of page is a new guide, never new code.
- A part of a page (a tile, a list, a block) is complete when it stands alone, with its own title and state. A widget
  is one such part shown outside the app. Do not build a widget as a screen of its own. (Target.)
- Add a tool only when an agent cannot reach a record at all. Name that record in the commit message.
- The fixed parts have native screens. Everything else is a page. A page draws no menu, sheet or dialog of its own.
  It asks the app for one. (Target.)
