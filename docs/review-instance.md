# The review Mac

App Review has only an iPhone. Coconuts needs a Mac. So we run one Mac for the reviewers: the review Mac. A reviewer
opens a web page, enters a password, and gets a pairing link. The iPhone then pairs with the review Mac as with any
Mac.

The owner decided this on 2026-12-10:

- The review Mac is a second Coconuts service on a Mac that we run, under its own macOS user.
- Its agent is a real model with no tools (`"tools": []` in the config of mote). It has its own API key, with a spend
  limit at the provider.
- Only App Review uses it. The password is in the sign-in information of the submission in App Store Connect. It is
  in no file of this repository.
- One exception to the rule that the relay sees no secret: the pairing link of the review company passes the relay in
  plain text. See [The exception](#the-exception).

## The parts

| Part | Where | What it does |
| --- | --- | --- |
| The page | `links/src/worker.js`, `https://coconuts.acme.example/review` | Asks for the password. Shows the link as a button "Open Coconuts" and as text. |
| The desk of the relay | `relay/src/review.js`, routes `/v1/review/*` | Checks the password. Holds the request until the review Mac answers. Keeps the limits. |
| The desk of the Mac | `scripts/review_desk.py` | Asks the relay for requests. Makes each link with `coconuts member invite`. Writes the first messages, removes old members, saves the sample pages. |
| The agent folder | `review/agent/` | The template of the agent: `config.json`, `SOUL.md`, and `layout.json` of the company, with the tabs Finance, Product and Support. |
| The sample pages | `review/pages/` | The pages of the Finance, Product and Support tabs, with made-up figures: the boards of the App Store screenshots. `scripts/fixture_boards.py` writes them, with the pages of the fixture of the tests. Do not edit them by hand. |
| The submission | `scripts/appstore.py` | `listing` writes the sign-in information. `submit` and `public-testflight` stop while the review Mac is offline. |

The pairing itself did not change. Each reviewer iPhone gets an ordinary one-time link (`coconut://pair/<token>`,
one use, ten minutes) and becomes a new member of the review company, with a private chat
(docs/team-log.md, "Phones of a Mac with no person").

The review Mac has no open port. Its desk asks the relay with a long poll, as the relay sidecar does.

## Limits

| Limit | Value | Where |
| --- | --- | --- |
| Requests for a link from one IP | 5 a minute, right or wrong password | `REVIEW_LINKS` in `relay/wrangler.toml`, `REVIEW_PAGE` in `links/wrangler.toml` |
| Links in all | 30 an hour, 200 a day | `REVIEW_HOURLY`, `REVIEW_DAILY` (variables of the relay), else the defaults in `relay/src/review.js` |
| Open requests | 8 | `MAX_QUEUE` in `relay/src/review.js` |
| Wait for the review Mac | 20 seconds | `ANSWER_SECONDS` |
| Members at one time | 20 | `max_members` in `desk.json` |
| A member without a message | removed after 48 hours | `expire_hours` |
| A member that never paired | removed after 60 minutes | `unpaired_minutes` |
| Spend of the agent | the limit of the API key | the provider |

The relay sidecar of one Mac keeps 31 phones (`team_phone_admin.RELAY_PHONES`). Keep `max_members` well under it.

## Set it up

The commands below use these names. Change them in one place if you choose others.

```sh
REVIEW_USER=coconutreview
REVIEW_HOME=/Users/$REVIEW_USER
INSTALL=$REVIEW_HOME/Coconut
DATA=$INSTALL/.runtime/host
DESK=$REVIEW_HOME/review-desk
SPACE="App Review"
AGENT_HOME="$REVIEW_HOME/Coconut Spaces/App Review"
HELPERS=/Applications/Coconut.app/Contents/Helpers
PYTHON=/opt/homebrew/bin/python3     # Python 3.11 or later
AS_REVIEW="sudo -u $REVIEW_USER -H env COCONUT_INSTALL_DIR=$INSTALL"
```

What was checked: on 2026-12-10 the steps 2 to 7 ran on a Mac as an ordinary user, in a scratch folder, against a
relay on that Mac (`npx wrangler dev`), with the `coconut` tool of Coconut.app 2026.12.10 (2303). A request to
`/v1/review/links` and a post to the page gave a link in under a second. Not checked: the macOS user and `sudo -u`
(step 1), the two launchd files (steps 4 and 8), a turn of the agent with a real key (step 6), and a real iPhone
(step 10). Check those when you do them.

### 1. The macOS user

```sh
sudo sysadminctl -addUser "$REVIEW_USER" -fullName "Coconuts Review" -password -
```

`-password -` asks for the password. Do not make the user an admin. The user needs no login at the screen: launchd
starts its two programs (steps 4 and 8).

The Mac must stay awake and on the network. Turn off sleep in System Settings, Energy. After a restart, a Mac with
FileVault waits for a person to unlock the disk.

### 2. The source

The review service runs from a Git checkout in the home of the review user. It does not update by itself. That is
on purpose: the Mac that App Review uses changes only when a person changes it.

```sh
sudo -u $REVIEW_USER -H git clone https://github.com/antiwork/coconuts-for-work.git "$INSTALL"
```

A checkout has no company file, so it is the example company and reaches no relay. Give the checkout the company
file of the deployment before the service starts, and before each `git pull` of a checkout from before the company
file ([company.md](company.md)):

```sh
sudo -u $REVIEW_USER -H cp company.json "$INSTALL/company.json"
sudo -u $REVIEW_USER -H $PYTHON "$INSTALL/scripts/company.py" check    # names the company and the file
```

`scripts/review_desk.py`, `review/agent` and `review/pages` are in the checkout only. An install from Coconut.app
does not carry them.

### 3. The relay route and the phones

`coconuts settings phones on` is made for the login item of Coconut.app. This service runs under launchd without
that login item, so do its two steps by hand, before the first start:

```sh
$AS_REVIEW COCONUT_SIDECAR=$HELPERS/tunnel-sidecar $PYTHON "$INSTALL/scripts/tunnel.py" route --data-dir "$DATA"
sudo -u $REVIEW_USER -H sh -c "umask 077; : > '$DATA/team-phones'"
```

The first command registers a relay route of its own (`$DATA/tunnel/route.json`) and builds the push helper
(`$DATA/push/push-encrypt`), which needs the Command Line Tools. Without the helper the phones work, with no
notifications: the command says so. The second command turns the phones on.

### 4. The service

The Coconuts of this Mac uses the ports 8960 and 8961. The review service takes 8980 and 8981. Check that nothing
uses them: `lsof -nP -iTCP:8980 -iTCP:8981 -sTCP:LISTEN`.

This is the same start as a service for a test on this Mac: `scripts/host.py serve` with its own data folder and
ports, and the helpers of Coconut.app. By hand, to try it:

```sh
$AS_REVIEW COCONUT_TUNNEL_PORT=8981 COCONUT_SIDECAR=$HELPERS/tunnel-sidecar COCONUT_TEAM_HELPER=$HELPERS/team-helper \
  $PYTHON "$INSTALL/scripts/host.py" serve --data-dir "$DATA" --port 8980
```

It prints "Coconuts is listening on 127.0.0.1:8980" and "The phones of the members connect through the relay
sidecar". `$DATA/tunnel/status.json` then says `"state":"connected"`. Stop it with Control-C.

To keep it running, give launchd this file as `/Library/LaunchDaemons/com.acme.coconuts.review.plist` (owner
`root:wheel`, mode 644), with the paths written out:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.acme.coconuts.review</string>
  <key>UserName</key><string>coconutreview</string>
  <key>WorkingDirectory</key><string>/Users/coconutreview/Coconut</string>
  <key>ProgramArguments</key><array>
    <string>/opt/homebrew/bin/python3</string>
    <string>/Users/coconutreview/Coconut/scripts/host.py</string>
    <string>serve</string>
    <string>--data-dir</string><string>/Users/coconutreview/Coconut/.runtime/host</string>
    <string>--port</string><string>8980</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>HOME</key><string>/Users/coconutreview</string>
    <key>USER</key><string>coconutreview</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>COCONUT_TUNNEL_PORT</key><string>8981</string>
    <key>COCONUT_SIDECAR</key><string>/Applications/Coconut.app/Contents/Helpers/tunnel-sidecar</string>
    <key>COCONUT_TEAM_HELPER</key><string>/Applications/Coconut.app/Contents/Helpers/team-helper</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>/Users/coconutreview/Coconut/.runtime/host/logs/service.log</string>
  <key>StandardErrorPath</key><string>/Users/coconutreview/Coconut/.runtime/host/logs/error.log</string>
</dict></plist>
```

```sh
sudo -u $REVIEW_USER -H mkdir -p "$DATA/logs"
sudo launchctl bootstrap system /Library/LaunchDaemons/com.acme.coconuts.review.plist
sudo launchctl print system/com.acme.coconuts.review | grep -E "state|pid"
```

Nobody ran this file under launchd yet. If the service does not start, read `$DATA/logs/error.log`.

The helpers are the ones of the Coconut.app of this Mac, so they change when that app updates. The service starts
its sidecar again only at its own start. After an update of Coconut.app, start the review service again:
`sudo launchctl kickstart -k system/com.acme.coconuts.review`.

### 5. The company and the agent

```sh
$AS_REVIEW $PYTHON "$INSTALL/scripts/team.py" --data-dir "$DATA" create --name "$SPACE" --member-name "Review Mac"
sudo -u $REVIEW_USER -H mkdir -p "$AGENT_HOME"
sudo -u $REVIEW_USER -H cp "$INSTALL/review/agent/config.json" "$INSTALL/review/agent/SOUL.md" "$INSTALL/review/agent/layout.json" "$AGENT_HOME/"
$AS_REVIEW $HELPERS/coconuts agent new "Demo" --home "$AGENT_HOME"
$AS_REVIEW $HELPERS/coconuts agent add "Demo"
$AS_REVIEW $HELPERS/coconuts agent connect-chat "Demo" --confirm
$AS_REVIEW $HELPERS/coconuts company
```

The last command shows the company as active, with the agent Demo. `scripts/team.py create` is used because the
`coconut` tool of 2026.12.10 (2303) has no `team create`. A newer tool has `coconuts company create "$SPACE"` and
`coconuts setup company`, which do the same. They were not run here.

The agent folder is the template of `review/agent`:

- `config.json` has `"tools": []`. mote then gives the model no tool, and runs no tool that the model names
  (`vendor/mote/tools.py`). The prompt is `SOUL.md` and the owner, nothing else (`vendor/mote/home.py`).
- The model is small (`claude-haiku-5-5`), the effort is low, and an answer has at most 2048 tokens.
- `SOUL.md` says what the agent is, that it has no tools, and what it declines.
- `layout.json` is the file of the layouts of the company: its `tabs` give each reviewer's phone the tabs Finance, Product and Support, with
  the pages of `review/pages` (`skills/coconut/references/layout.md`).

Do not connect the agent to anything: no `decide.json`, no skills, no calendar.

### 6. The key of the model

Make an API key only for the review Mac, in a workspace of its own with a spend limit
(https://console.anthropic.com/settings/workspaces, then Limits). The runner reads the key from the `.env` of the
agent folder before the key file of the data folder (`backend/coconut/runner/mote.py`, `key_place`), so the key is
the key of this agent only:

```sh
sudo -u $REVIEW_USER -H sh -c "umask 077; cat > '$AGENT_HOME/.env'"    # type ANTHROPIC_API_KEY=..., then Control-D
(cd "$INSTALL/backend" && $AS_REVIEW $PYTHON -m coconut.runner status --data-dir "$DATA")
```

The status says "mote: signed in" when a file has a key. After a start of the service, the runner waits 90 seconds
before the first turn of a new home (docs/architecture.md, "The runner of Coconuts").

### 7. The secrets of the relay

Two secrets, each stored only as its SHA-256. The relay never has the password or the token itself.

```sh
# The host token: the desk of the Mac makes it and prints only its hash.
sudo -u $REVIEW_USER -H $PYTHON "$INSTALL/scripts/review_desk.py" token --data "$DESK"
(cd relay && npx wrangler secret put REVIEW_HOST_TOKEN_HASH --config wrangler.company.toml)       # paste the hash

# The review password: choose a long one, for example five random words. The command asks for it and does not show it.
$PYTHON scripts/review_desk.py hash
(cd relay && npx wrangler secret put REVIEW_KEY_HASH --config wrangler.company.toml)              # paste the hash
```

The password is not typed into a command line, so it is in no shell history. The page and the relay compare it
without the companies around it. Anyone with the password can get a pairing link, and each link costs a little of the
spend limit. The limits above bound that.

Deploy the relay before the secrets, and the page after the relay:

```sh
(cd relay && npm ci && npm run deploy)     # adds the ReviewDesk class (migration v7) and two rate limits
(cd links && npm ci && npm run deploy)        # adds /review, the binding RELAY and one rate limit
```

`https://coconuts.acme.example/review` needs no new DNS record and no new route: the route of `links/wrangler.toml`
already covers each path of the host.

Then give the password to App Store Connect. It goes through two secrets of the environment `mac-release`
(https://github.com/antiwork/coconuts-for-work/settings/environments), and the `listing` action of the workflow "App Store"
writes them into the review details of the version and of TestFlight:

```sh
gh secret set APP_REVIEW_DEMO_NAME --env mac-release --repo antiwork/coconuts-for-work --body review
gh secret set APP_REVIEW_DEMO_PASSWORD --env mac-release --repo antiwork/coconuts-for-work     # asks for the value
gh workflow run app-store.yml --repo antiwork/coconuts-for-work -f action=listing
gh workflow run app-store.yml --repo antiwork/coconuts-for-work -f action=status   # says set or missing, never the value
```

App Store Connect needs a user name beside the password. The page asks for none, and the review notes say so.

### 8. The desk

```sh
sudo -u $REVIEW_USER -H cp "$INSTALL/review/desk.example.json" "$DESK/desk.json"
sudo -u $REVIEW_USER -H $PYTHON "$INSTALL/scripts/review_desk.py" once --data "$DESK"
```

Edit `$DESK/desk.json` first if you chose other names. `once` saves the three pages, removes old members and asks
the relay one time. It prints one line for each thing that it did, and one line for each thing that failed.

To keep it running, `/Library/LaunchDaemons/com.acme.coconuts.review-desk.plist` (owner `root:wheel`, mode 644):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.acme.coconuts.review-desk</string>
  <key>UserName</key><string>coconutreview</string>
  <key>ProgramArguments</key><array>
    <string>/opt/homebrew/bin/python3</string>
    <string>/Users/coconutreview/Coconut/scripts/review_desk.py</string>
    <string>run</string>
    <string>--data</string><string>/Users/coconutreview/review-desk</string>
  </array>
  <key>EnvironmentVariables</key><dict>
    <key>HOME</key><string>/Users/coconutreview</string>
    <key>USER</key><string>coconutreview</string>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>/Users/coconutreview/review-desk/desk.log</string>
  <key>StandardErrorPath</key><string>/Users/coconutreview/review-desk/desk.log</string>
</dict></plist>
```

```sh
sudo launchctl bootstrap system /Library/LaunchDaemons/com.acme.coconuts.review-desk.plist
```

What the desk does:

- It asks the relay for requests, 25 seconds at a time. While the relay or the network is down it waits 5 seconds,
  then longer, up to a minute, and tries again.
- For each request it makes a member "Reviewer <date> <number>" and answers with the link. It deletes the picture
  of the link that the tool writes. It prints no link.
- It writes the first messages of the agent into the chat of the new member (`seed` in `desk.json`). This is a send
  outside a turn: `POST /v1/gateway/messages` with the token of the bridge file (docs/team-log.md, "A send outside a
  turn").
- Once a day it saves the pages of `review/pages` again, under the keys `grow`, `ship` and `support`
  (`coconuts page save --audience people`).
- Each minute it removes the members that never paired. At `quiet_hour` (UTC) it removes the members without a
  message for `expire_hours`, in one batch: each removal of a paired member restarts the relay sidecar, and the other
  phones connect again a few seconds later. At `max_members` it removes the member that was unused the longest.
- It removes only members whose name starts with `member_prefix`.

### 9. Check without a phone

```sh
curl -s https://coconuts-relay.acme.example/v1/review/health     # {"ok":true,"seen":...,"age":<under 90>}
curl -s -o /dev/null -w '%{http_code}\n' https://coconuts.acme.example/review     # 200
sudo -u $REVIEW_USER -H tail "$DESK/desk.log"
```

### 10. Check with a test phone

1. Install the build that goes to review. Open it: it shows "Pair with your Mac".
2. In Safari on that iPhone open `https://coconuts.acme.example/review` and enter the password.
3. Tap "Open Coconuts". The phone pairs. If the app does not open, copy the link and paste it under "Or paste a link
   from your Mac".
4. Finance, Product and Support show the sample pages. Chat has the chat with Demo and its first messages.
5. Send a message. The answer comes in a few seconds. Send one more and lock the phone: a notification comes.
6. Settings, "Unpair this iPhone". Do the steps again: the phone gets a new, empty chat.
7. `$AS_REVIEW $HELPERS/coconuts member` lists the members. `desk.log` has one line for each link.

Do this check before each submission. `scripts/appstore.py submit` and `public-testflight` check only that the review
Mac asked the relay for work in the last 90 seconds, and that the review details have the sign-in information.

## Turn it off

- At once, for everyone: `(cd relay && npx wrangler secret delete REVIEW_KEY_HASH --config wrangler.company.toml)`. Each route of the desk then
  answers 503 `{"error": "off"}`, and the page says that the review is closed. A new `wrangler secret put` turns it
  on again, also with a new password.
- The desk of the Mac: `sudo launchctl bootout system/com.acme.coconuts.review-desk`.
- The service: `sudo launchctl bootout system/com.acme.coconuts.review`. The paired phones then say that the Mac
  is offline.
- One phone: `$AS_REVIEW $HELPERS/coconuts member remove <member ID>`.
- The spend: lower the limit of the API key, or delete the key.

A phone that paired stays paired after the password changes, until its member is removed.

## Update the review service

```sh
sudo -u $REVIEW_USER -H git -C "$INSTALL" pull --ff-only
sudo launchctl kickstart -k system/com.acme.coconuts.review
sudo launchctl kickstart -k system/com.acme.coconuts.review-desk
```

A turn that runs at the restart starts again (docs/architecture.md, "Recovery of a turn").

## The exception

The rule of the relay is that it sees routing IDs, times and sizes, never content and never a secret
(relay/README.md). The desk breaks that rule in one place: the answer of the review Mac to a request is a pairing
link, and the link holds the one-time pairing code of the review Mac. It passes the relay Worker and the links Worker
in plain text, inside TLS.

The owner accepted this on 2026-12-10 for the review company only, because a reviewer has no second device to carry a
code, and nobody on our side can act when a reviewer starts. What bounds it:

- The link is for the review Mac only. That Mac has one company with sample pages and an agent with no tools. It has
  no data of a customer.
- A link works once, for ten minutes, and makes a new member with an empty chat. It reads no chat of another person.
- The relay keeps the link only in the memory of the two open requests. It stores and logs nothing of it
  (`relay/src/review.js` has no `console` call, `[observability]` is off in both Workers, and the tests check it).
- The password and the host token are in the relay only as hashes.

Whoever runs the relay could still read a link as it passes, and pair a phone with the review Mac. No other Mac uses
these routes, and no other pairing may: a link of a person's Mac never goes through them.
