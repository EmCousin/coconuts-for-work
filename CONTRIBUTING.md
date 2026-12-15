# Contributing

## Direction

Coconuts is the app to run your business on GitHub, in a natural way, with an agent built in. Next comes a GitHub alternative for businesses: code, accounting and support. It is not a consumer tool.

[VISION.md](VISION.md) has the whole direction. Read it before you start, and check your change against it before you merge. A change that fits a consumer tool better than a business is off track: say so and stop, also when somebody asked for it. Only the owner changes VISION.md. A pull request that changes it, or that removes the sentence above from this file, fails `python3 scripts/vision_check.py`, and `main` does not take it without the owner's review.

VISION.md also lists what is decided: questions that were open and that the owner settled. A pull request builds to that list. It does not argue one of them again, and it does not settle a question that the list leaves open.

## Principle: a thin client over the harness

Coconuts is a client for the harness of each agent. The harness runs each turn and takes it from the service over `/v1/gateway/*` (`backend/coconut/gateway_bridge.py`).

- Before you add a feature, check if the harness already has it. Use the native feature or setting.
- Prefer to delete code. A change that removes a Coconuts layer is better than a change that adds one.
- Keep a Coconuts copy of the data of a harness only when an app must show it. The agent folder owns the files of an agent, and Coconuts changes none of them except the pages with `pages_in_files` (see the table in [architecture](docs/architecture.md#ownership)).

## The service first, then the command, then the app

A capability lands in this order:

1. A function of the service, with a route for a tool of the Mac (the token of the bridge file, as `backend/coconut/team_groups.py`, `_team_route`).
2. A `coconuts` command that calls the route (`mac/Sources/CoconutTool`, `mac/Sources/CoconutKit`). The command line is the full client of the service, and it is what an agent uses: an agent has no special tools, it runs the command in a shell (`skills/coconut`).
3. The phone app, which is one more client. It comes after the command, or with it.

A command is one noun, then a verb, and the noun alone lists: `coconuts company`, `coconuts company join`, `coconuts chat create`. The nouns are the words that the app shows a person: company, member, agent, chat, page, spend. Add no command with an older word (space, team, direct, phones, group, card). An earlier name keeps working, and the help does not list it.

A pull request that adds a screen for something that the command cannot do says why.

## Changes

- Work directly on `main` and push. Do not open a pull request unless asked.
- Make each commit one focused change and describe the resulting behavior in its message.
- `docs/` holds only setup, architecture and the relay protocol. Fix a page there when your change makes it wrong. Do not add pages for reports, plans or one change.
- Write docs and comments in short, plain sentences in the present tense.

## Say which model wrote a commit

Each commit says which model wrote it, who served that model, and what the model was asked. When a change goes wrong months later, the prompt is the fastest way to learn what the change was for, and the model and the provider say which system did the work.

The record is three [git trailers](https://git-scm.com/docs/git-interpret-trailers). They are the last paragraph of the commit message, after the `Design rules:` line and a blank line:

```
Design rules: none broken

AI-Model: claude-opus-5-5
AI-Provider: Anthropic
AI-Prompt: Let a person give a chat a color.
AI-Prompt: Keep the choice in layout.json, as the bar does.
```

- `AI-Model` is the exact ID of the model, as the tool reports it (`claude-opus-5-5`, `gpt-5.4`). It is not the name of a product or of a tool. Write the line again for each more model that wrote a part.
- `AI-Provider` is who served the model: `Anthropic`, `OpenAI`, `Amazon Bedrock`, `Google Vertex AI`.
- `AI-Prompt` is one line for each prompt, in their order, in the words that were used. A long prompt goes on with lines that start with a space. Write the prompts that made the change what it is. Leave out "yes" and "continue".
- A commit that no model wrote has `AI-Model: none` and nothing else.
- `AI-Model` names the model, so a commit needs no `Co-Authored-By` line for a model. A `Co-authored-by:` line for a person can stand in the same paragraph.

The prompts are public with the commit, and this repository is public. Before you write a prompt down, write `[redacted]` in the place of:

- a name, a mail address, a phone number, an address and each other personal detail, of a customer, a colleague or any other person;
- a secret: a key, a token, a password, a link that gives access;
- a detail of a customer, of money, of the law or of security that is not public;
- the name of a company and what is specific to it ("Keep the company out", below).

When a prompt is mostly such details, write what it asked for in your own words and start the line with `(summarised)`. Never leave a prompt out because it needs this work.

Where the record goes:

- Each commit has it, with the prompts that led to that commit. `main` takes a pull request with a merge commit, or with a squash that keeps the commit messages, and it takes pushes. So the message of each commit is what `git log --format='%(trailers:key=AI-Model)'` and `git log --grep='AI-Prompt:'` find on `main`. A pull request with more than one commit merges with a merge commit, because a squash joins the messages and only the last paragraph stays a trailer.
- The description of a pull request ends with the same paragraph, with the prompts of all its commits, so a reader of the pull request has them.

The check `provenance` (`scripts/provenance_check.py`) fails a pull request, or a push to `main`, with a commit that has no such paragraph. A merge commit needs none. The check also fails a prompt, in a commit or in the description, that has a mail address, a phone number or a text with the shape of a key. It cannot tell a name or a private number from other words: that part is the work of the author and of the reader. The same check is the `commit-msg` hook of `.githooks`.

## Show a change that a person can see

Each pull request that changes what a person sees has a screenshot or a video of **before** and of **after**. This is a requirement, and a pull request without them is not ready for review.

- What a person sees: a screen, a tab, a page of the fixture, a text, a color or a motion of the app (`exact/`), the window of the Mac app (`mac/`), the site (`site/`), a page of the relay or the links, the App Store listing.
- Show the phone and the Mac where both show the change, in light and in dark. For a flow or a motion, a video is better than stills.
- Take them from the change as it runs: `bun exact.mjs verify` writes screenshots of each screen into `exact/.exact/verify/`, and `bun exact.mjs web` serves the app. For "before", use a second worktree at `origin/main`.
- Put them in the description, under "Before / After", in a table. Attach the files with `gh pr create --attach ./before.png --attach ./after.png` or `gh pr edit --attach`, or drop them into the description. Never commit them to the repository.
- When nothing that a person sees changes (the service, the docs, a skill, CI), write one line in the description instead: `Before/After: nothing a person sees changes (<why>)`.

The check `evidence` (`scripts/evidence_check.py`) fails a pull request that changes such a file and has neither two pictures or videos nor that line.

## Code

- The backend uses the Python standard library only. Do not add a dependency without a strong reason.
- Keep modules small and single-purpose. Do not grow `backend/coconut/service.py`.
- Do not hold the service lock during subprocess calls, network calls, or full table reads.
- The apps are in `exact/` (`docs/exact.md`). `mac/` holds Coconut.app without a window and the `coconuts` tool, built with SwiftPM (`mac/README.md`).
- The relay is a Cloudflare Worker in plain JavaScript with exact dependency pins.

## Tests

The main check is manual QA: build the change and use it the way a person would (see [AGENTS.md](AGENTS.md)). The
tests are few, and they are no substitute for that. The check `tests` (`.github/workflows/tests.yml`) runs them on each
pull request and each push to `main`:

- `python3 -m unittest discover -s scripts/tests`: the unit tests of the service and of the scripts, and the end to end
  tests (`scripts/tests/test_e2e_*.py`).
- `node --test test/*.test.mjs` in `links/` and in `relay/`: the tests of the two Workers.

The tests of the app (`exact/app.test.contract`) run with `bun exact.mjs test web` in `exact/`. The job `app` of the
check runs them when a pull request changes `exact/`, with the Exact toolchain from the cache that `exact-updates.yml`
saves on `main` (docs/exact.md). While `main` has no such cache, the job says so in a notice and passes, and the tests
run by hand. A test that failed runs once more, alone (`scripts/app_tests.py`): when it then passes, the job passes and
names the test in a notice. Such a test is a fault to fix, not to leave. A step of a test waits on the clock for what
it reads (`clock data`, `clock settle`) and scrolls with the wheel: what a real read answers between two steps, and how
far the drag of a finger throws a list, depend on the speed of the machine.

An end to end test starts the real service on a scratch folder (`scripts/tests/e2e_support.py`) and talks to it as its
clients do: the operator and the agent on the routes of the `coconuts` command, or through the built command on a Mac
(`cd mac && swift build --product CoconutTool`); the phone of a member on the routes that the app reads; and a stand-in
harness, so no model runs. Nothing leaves the machine. Each one protects a decision of [VISION.md](VISION.md) or a core
flow, and its docstring names it, so a failure says in plain words what broke. Keep them few:

- Add one only for a decision of VISION.md or a core flow, never for a detail that a unit test can hold.
- A test that fails now and then is worse than none. It has no sleep, only a wait with a limit, and it depends on
  nothing of the Mac that runs it.
- A new route of the app gets a line in `scripts/tests/test_e2e_contract.py`, with the command that does the same.
  That test fails until it has one ("The service first, then the command, then the app", above).

Add a unit test only where that part of the code already has tests.

## Keep the company out

Coconuts for Work is for any business. What is specific to Gumroad or Antiwork stays in their own repositories: their
people, their agents, their customers, their numbers, their internal issues. Here, write "the owner" for the person who
decides, "Acme" for a company in an example and "Juno" for an agent in an example.

The check `generic` (`scripts/generic_check.py`) fails a pull request with a line that names the company outside of an
allowed use. An allowed use is structural (this repository, its code owner, the harness, the publisher of the
license), and the script lists each one with its reason. No value of a deployment is one: not a bundle ID, not a host. A new kind of use needs a new entry there, in a pull request
that says why. Run the check on each commit with `git config core.hooksPath .githooks`, once for each clone. That
also turns on the hook of the check `provenance`.

The values of one deployment (who signs the apps, the bundle IDs, the hosts of its Workers) are not in a file of this
repository either. They are in the company file of that deployment, and each script, workflow and Worker reads it
through `scripts/company.py` ([docs/company.md](docs/company.md)). The files that a tool reads by itself hold the
example company "Acme" of `company.example.json`. A new value of a deployment is a new key of `company.schema.json`,
never a literal.

The repository has two commit hooks: the check above and the check `provenance`. The release agent starts the Mac
release workflow twice a day.

