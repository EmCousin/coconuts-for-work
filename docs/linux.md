# Coconuts on Linux

Omarchy can run the Python service and the Exact browser app. The native Exact client is an experimental build target.

## Prepare the web build

Use Bun 1.4.2 or later and Rust via rustup. Set `EXACT` to the Exact checkout named in [Coconuts on Exact](exact.md). In the SDK checkout, run `bun install --frozen-lockfile` and `cargo fetch --locked` before the first build. The pinned SDK also needs this toolchain for the web target:

```sh
rustup toolchain install nightly-2026-08-21 --profile minimal --component rust-src --component llvm-tools
```

To open Coconuts on this computer, use [the live browser setup below](#open-the-live-app-on-this-computer). Exact's `bun exact.mjs web` development server (usually port 8765) opens the unpaired client. `COCONUT_FIXTURE=1` makes test data available to the test runner; it does not start a demo.

## Build the native desktop client

The native build also needs Rust and the pinned Linux Hermes bundle from Exact's vendored ibex installer. The public download for the pinned bundle currently returns HTTP 404. If you have a matching Hermes installation, set `HERMES_LEAN_SYS_DIR` to it before building:

```sh
(cd exact && COCONUT_FIXTURE=1 bun exact.mjs linux)
```

Run the binary whose path the build prints. To build against a real deployment, use the deployment's company file and leave `COCONUT_FIXTURE` unset:

```sh
COCONUTS_COMPANY=/path/to/company.json scripts/exact-own-id.sh linux
```

See [the company of a deployment](company.md) for what belongs in that file. Live pairing uses that deployment's relay. Live pairing on the Linux client has not been verified.

## Run the local service

From the root of a checkout you intend to keep, install and start the user unit. It needs Python 3.11 or later and no root access:

```sh
unit="$(systemd-escape --path --template=coconuts@.service "$PWD")"
install -Dm644 linux/coconuts@.service "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/coconuts@.service"
systemctl --user daemon-reload
systemctl --user enable --now "$unit"
curl --fail http://127.0.0.1:8960/health
```

The service stores its data in `${XDG_STATE_HOME:-$HOME/.local/state}/coconuts` and listens on loopback. Use `journalctl --user -u "$unit"` for logs and `systemctl --user disable --now "$unit"` to stop it and turn off autostart. Stopping the service leaves its data in place.

To check the local runner without model credentials, run `python3 scripts/runner_check.py` from the checkout.

## Create a company on this computer

With the service running, create a local company. This doesn't need a relay, a company configuration file, or the company sync helper.

```sh
data="${XDG_STATE_HOME:-$HOME/.local/state}/coconuts"
python3 scripts/team.py --data-dir "$data" create --local --name "My company"
```

Then [open the live browser app](#open-the-live-app-on-this-computer). A local company stays on this computer: it can't send invites, pair a phone, or publish a page to the web. GitHub access still needs an internet connection.

## Sync a company

The Linux service can use the Python company helper. From the checkout root, install the helper in the service's state directory:

```sh
data="${XDG_STATE_HOME:-$HOME/.local/state}/coconuts"
uv venv --python /usr/bin/python3 "$data/team-venv"
uv pip install --python "$data/team-venv/bin/python" -r linux/requirements.txt
"$data/team-venv/bin/python" scripts/team.py --data-dir "$data" build
```

Use a [deployment company file](company.md) with a reachable HTTPS relay. With the service running, `python3 scripts/team.py --data-dir "$data" create --name "Example Team"` creates a company. Replace `create --name "Example Team"` with `join` to join an existing company using an invite link on standard input.

The Linux helper uses the service's existing periodic sync. Run `python3 scripts/team.py --data-dir "$data" sync` to sync immediately.

## Pair a phone with this host

Create or join the company first. Install the Python relay host from the checkout root. It needs Python 3.11 or later and three Python packages; it needs no Swift compiler or native app.

```sh
data="${XDG_STATE_HOME:-$HOME/.local/state}/coconuts"
uv venv --python /usr/bin/python3 "$data/tunnel-venv"
uv pip install --python "$data/tunnel-venv/bin/python" -r scripts/tunnel-requirements.txt
python3 scripts/tunnel.py route --data-dir "$data" --relay https://relay.example
touch "$data/team-phones"
unit="$(systemd-escape --path --template=coconuts@.service "$PWD")"
systemctl --user restart "$unit"
python3 scripts/tunnel.py status --data-dir "$data"
```

Replace `https://relay.example` with the HTTPS relay in your [deployment company file](company.md). When status is `connected`, make a one-time link:

```sh
python3 scripts/pairing.py --data-dir "$data" --member "Member name"
```

Paste the link into Coconuts on the iPhone. If the host has more than one company, add `--company` with its name or ID. The Python relay host carries phone requests; encrypted phone notifications still use the macOS notification helper. If needed, check `logs/tunnel-error.log` in the service data directory.

## Open the live app on this computer

Start the service and create a local company, or create or join a company on your deployment's relay using the steps above. Sign in to GitHub with `gh auth login` if `gh auth status` shows no account. The browser inbox reads the repository you pass to `--repo` using that login.

Enable the local service's device routes and restart it:

```sh
data="${XDG_STATE_HOME:-$HOME/.local/state}/coconuts"
unit="$(systemd-escape --path --template=coconuts@.service "$PWD")"
touch "$data/team-phones"
systemctl --user restart "$unit"
```

From the checkout root, build and launch:

```sh
(cd exact && COCONUT_LOCAL=1 COCONUT_FIXTURE=0 bun exact.mjs web-build --render none --out dist/local-web)
python3 linux/local-ui.py --data-dir "$data" --dist exact/dist/local-web \
  --repo OWNER/REPO --member "Desktop browser"
```

Open the private URL that `linux/local-ui.py` prints on port 8970 and leave the launcher running. The browser connects directly to the service and does not need a phone pairing link. Use the same member name on later launches, or pass an existing phone member ID on the first launch to use that member's chats. If the service has more than one active company, pass `--company` with its name or ID. To configure the company agent to use the same repo, add `--agent-folder /path/to/agent`.

The browser talks to the service on this computer. The GitHub token stays in the launcher. Company sync and phone connections still use the deployment relay.

## Let the agent answer

Signing in to GitHub lets Coconuts read your repo. For chat replies, the agent also needs access to a model. With the default runner, mote, save your model API key without putting it in shell history:

```sh
read -rs -p 'Anthropic API key: ' key
printf '\n'
printf 'ANTHROPIC_API_KEY=%s\n' "$key" | PYTHONPATH=backend python3 -m coconut.runner key --data-dir "$data"
unset key
```

If you already use Claude Code, you can use its existing login instead. Check `claude auth status`, then run `PYTHONPATH=backend python3 -m coconut.runner use claude-code --data-dir "$data"` and restart the service. If the service can't find `claude`, set `COCONUT_CLAUDE` to the absolute path from `command -v claude` in the service environment.
