# Set up a Mac, from the first step to the last

This guide is for an agent in a terminal on the Mac, for example Claude Code that the window of Coconut.app started. Do each step in order, and do not stop between steps. A person is at the Mac, but ask them only where a step says **Ask**.

Each step has the same parts: **Check** (is it done already?), **Do** (the command), **Expect** (what success prints), **If it fails**. When the check says done, go to the next step. Each command is safe to run twice.

`coconuts` is `/Applications/Coconut.app/Contents/Helpers/coconuts`, or the path that the message that started you gave. Run it by its full path. One command says where everything stands, and each step reads it again:

```
coconuts setup --json
```

Rules for the whole guide:

- Never read, copy or use the login of Claude Code, of `gh` or of another tool: no token file, no keychain, no `claude setup-token`, no `gh auth token`. The agent of Coconuts gets its own key, or it runs Claude Code as the person does.
- Never write a key into a command line, a file of yours, a message or a note. A key goes only through standard input into `coconuts agent key --stdin`.
- Do not run `gh auth login`, `gh auth logout`, `claude auth login` or `claude auth logout`. They are steps of the person.
- Change nothing in the install folder (`install` in the JSON, by default `~/Coconut`), and write no file yourself: each change of this guide is a command of `coconut`.
- Run each `coconut` command as this guide writes it, alone on its line. Never add `--take-over` to a command.

## 1. Coconuts, the company and the iPhone

**Check.** Run `coconuts setup --json` and read `next_step`.

| `next_step` | Do |
|---|---|
| `install` | The app installs Coconuts. Tell the person: "Open Coconuts in the Applications folder and press Install Coconuts." Run the check again each 20 seconds, for up to 5 minutes. |
| `space` | Run `coconuts setup company`. It makes the company of the person, the agent and the folder of the agent, with the name of the Mac account. |
| `joining` | Wait 30 seconds and check again, up to 5 minutes. |
| `phone` | This step is the person's. Tell them once: "Open Coconuts on the Mac. Its window shows a code for your iPhone." Then go on with step 2. Do not wait for the phone. |
| `unknown` | The service does not answer. Wait 20 seconds and check again, up to 3 times. Then stop and tell the person the line that the command printed on the standard error. |
| `none` | Go on. |

**Expect.** `agent` and `agent_folder` have a value. The rest of the guide calls that folder `<agent folder>`.

Read `outside` now. When it is `true`, a program of the person's own already runs this agent and answers its chats. Then **skip steps 2 and 4**: Coconuts writes nothing into that folder, gives that agent no key and chooses no harness for it. Do steps 3, 5 and 6, and say it in the summary.

**If it fails.** `coconuts setup company` prints one line that says why. Tell the person that line and stop: without an agent folder no later step works. When `agent` is null and `other_agent` has a value, the agent of the company runs on another Mac: stop, and say that this Mac has nothing to finish.

## 2. The agent folder

Skip this step when `outside` is `true`.

The harness that Coconuts brings with it runs the agent in `<agent folder>`. It needs nothing made by hand: at its first run it makes `config.json` (with the name of the Mac account as the owner), `mcp.json`, an empty `BODY.md` (the memory of the agent) and the folders `skills`, `users`, `calendar`, `connectors` and `sessions`. It writes none of these when the file is there already. Coconuts itself keeps `memory/`, `calendar/`, `record/` and `pages/` there.

One file is better written now: the file that says who the agent is. Its name is `persona` in the JSON (for example `SOUL.md`). The harness reads it whole at each run. Without it, the harness writes a default that does not know Coconuts.

**Check.** `finish.agent_folder` in the JSON is `true`. Then the file is there: leave it as it is.

**Do.**

```
coconuts agent folder
```

It writes the starter text (`references/starter-persona.md` of this skill) with the names of the agent, the company and the person. It never changes a file that is there.

**Expect.** "Coconuts wrote <file>", or "<file> is there already". `coconuts setup --json` now has `finish.agent_folder: true`.

**If it fails.** The command prints one line. "has no agent yet": run `coconuts setup company` (step 1). "the runner of Coconuts is off": go on with step 3 and name it in the summary.

## 3. The skills

The install ships skills. The agent reads its own copy, in `<agent folder>/skills/`.

**Check.** `finish.skills` is `true`, and no item of `skills` has the state `older`.

**Do.**

```
coconuts skills install
```

**Expect.** One line for each skill: `copied`, `updated` or `kept`. A second run prints `kept` for each. A skill that a person changed is kept as it is, and the line says so: that is right, do not replace it by hand.

**If it fails.** The command prints one line. "has no skills" means an old Coconuts: run `coconuts update`, wait until `coconuts status` says `Last update result: installed`, and run the step again.

## 4. The model

Skip this step when `outside` is `true`: the person's own program answers.

The agent answers a chat with a model. It needs one of two things.

**Check.** `finish.model` is `true`. Then go to step 5. (`key` is `true` when the harness has a key, and `null` when the harness takes none. `model_by` says what answers: `key`, `login` or `outside`.)

When `harness` is `claude-code`, the person chose Claude Code before, and something is missing:

- `signed_in` is `false`: tell the person "Claude Code is signed out. Run `claude auth login` in Terminal, then tell me." Check again after the answer, one time, then go on.
- `harness_installed` is `false`: Claude Code is not on this Mac. Ask the question below with answer A only.

**Ask** the person this one question, and wait for the answer. Offer B only when `claude_code` in the JSON has a value.

> Your agent needs a model to answer you. Choose one:
> **A.** Copy an API key of your model provider to the clipboard (do not paste it here), then answer "A".
> **B.** Answer "B" to let the agent answer with the Claude Code of this Mac, as you use it.

**Do, for A.** The key goes from the clipboard into the command, and you never see it. Run this line as it is:

```
pbpaste | coconuts agent key --stdin; printf '' | pbcopy
```

The second part empties the clipboard, also when the command refused what was there. A key alone must start with `sk-ant-`, and is stored as `ANTHROPIC_API_KEY`. For each other key the person copies one line `NAME=key`, with `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `OPENAI_API_KEY` or `MOTE_KEY` as the name. The file is `<install>/.runtime/host/mote/mote.env`, with mode 0600. Do not read it.

When the person would rather type the key, tell them to run `coconuts agent key` (with the full path) in a Terminal window of their own: it asks for the key and does not show it. When the person pasted the key into your chat anyway, do not repeat it: ask them to copy it and answer "A", and tell them that the key is now in the record of this session, so a new key is safer.

**Do, for B.**

```
coconuts agent use claude-code
```

It writes the setting and starts the service again when its turns have ended. Each run of the agent then starts `claude` as the Mac account, with the login that Claude Code already has. Coconuts copies no token. Then run `coconuts setup --json`: when `signed_in` is `false`, tell the person to run `claude auth login` in Terminal themselves, and go on.

**Expect.** For A: one line that starts with "Coconuts keeps the key of the model", and `key: true` in `coconuts setup --json`. For B: "The harness of this Mac is claude-code", and `harness: "claude-code"` in the JSON. In both cases `finish.model` is `true`, and `model_by` is `key` or `login`.

**If it fails.**

- "This is not a key of a model" or "does not know this key by its shape": the clipboard held something else, or a key that needs its name. Tell the person the line, ask them to copy again, one time, then go on without it.
- "A program of your own answers for the agent", or "Coconuts has no record of which program answers": an outside adapter runs an agent of this Mac, or Coconuts cannot rule that out. The command changed nothing, and that is right. Do not add `--take-over`. Go on, and tell the person the line in the summary.
- The person answers neither A nor B: go on.

When `finish.model` stays `false`, the summary says: "The agent cannot answer yet: it has no model."

## 5. GitHub

The agent works in GitHub with the `gh` command, as the Mac account. Coconuts keeps one fact: the repository that holds the work of the company, in `<agent folder>/github.json`.

**Check.** Run `coconuts github status --json`. When `ready` is `true`, go to step 6. Else read its three fields. (`coconuts setup --json` asks `gh` only with `--github`; without it `finish.github` is null.)

**Do**, for the first field that is null:

1. `gh` is null. When `brew` is on this Mac, run `brew install gh`. Else tell the person: "Install the GitHub command from https://cli.github.com, then tell me." Check again.
2. `login` is null. Tell the person: "Open a new Terminal window and run `gh auth login`. Tell me when it is done." You do not run it: it is interactive, and it is the person's login. After the answer, check again. When `login` is still null after two tries, go on and name it in the summary.
3. `repository` is null. **Ask**: "Which repository on GitHub holds the work of your company? Answer as owner/name." Check that `gh` can read it, then store it:

   ```
   gh repo view <owner>/<name> --json nameWithOwner --jq .nameWithOwner
   coconuts github use <owner>/<name>
   ```

**Expect.** `coconuts github status` prints `gh: <path>`, `Signed in as: <login>` and `Repository: <owner>/<name>`.

**If it fails.** When `gh repo view` fails, the name is wrong or the account cannot read the repository: tell the person the line of `gh`, ask one more time, then go on without a repository.

Tell the person one thing about the phone, because the Mac cannot do it: "In Coconuts on your iPhone, open Settings, then GitHub, and sign in. The inbox then shows the issues and pull requests that are assigned to you." The phone asks GitHub itself. The Mac writes nothing for the inbox, so an issue shows there when it is assigned to the person on GitHub.

## 6. The end

**Check.** Run `coconuts setup --json --github` one more time.

No command on the Mac sends a test message as the person. The test is the person's: tell them "Write a message to <agent> in Coconuts on your iPhone. The answer comes in the same chat." When `next_step` is `phone`, the iPhone comes first: "Open Coconuts on the Mac and pair your iPhone with the code in its window."

Then print the summary: exactly five lines, each with what is true now. Take each from the JSON, not from what you did.

```
Company and agent: <company>, with the agent <agent> in <agent folder>.
Skills: <the count> installed in <agent folder>/skills.
Model: <by `model_by`: "the agent answers with a key of a model" (key) | "the agent answers with Claude Code" (login) | "your own program answers for the agent, and Coconuts changed nothing of it" (outside) | "none yet: the agent cannot answer">.
GitHub: <login>, repository <owner>/<name> | <what is missing>.
Left for you: <each thing that only the person can do, in one line, or "nothing">.
```

"Left for you" names, when they are true: pair the iPhone (`paired_phones` is 0), give a model (step 4), run `claude auth login` (`signed_in` is false), run `gh auth login`, name the repository, sign in to GitHub on the iPhone, write the first message to the agent.
