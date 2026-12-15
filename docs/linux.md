# Coconuts on Linux

Omarchy can run the Python service and the browser preview. The native Exact client is an experimental build target.

## Open the preview in a browser

Use Bun 1.4.2 or later and Rust via rustup. Set `EXACT` to the Exact checkout named in [Coconuts on Exact](exact.md). In the SDK checkout, run `bun install --frozen-lockfile` and `cargo fetch --locked` before the first build. The pinned SDK also needs this toolchain for the web target:

```sh
rustup toolchain install nightly-2026-08-21 --profile minimal --component rust-src --component llvm-tools
```

Then, from the Coconuts checkout:

```sh
(cd exact && COCONUT_FIXTURE=1 bun exact.mjs web)
```

Open the URL the command prints to see sample chats, pages, and GitHub issues. This does not need the Coconuts service or a GitHub login.

## Build the native desktop client

The native build also needs Rust and the pinned Linux Hermes bundle from Exact's vendored ibex installer. The public download for the pinned bundle currently returns HTTP 404. If you have a matching Hermes installation, set `HERMES_LEAN_SYS_DIR` to it before building:

```sh
(cd exact && COCONUT_FIXTURE=1 bun exact.mjs linux)
```

Run the binary whose path the build prints. To build against a real deployment, use the deployment's company file and leave `COCONUT_FIXTURE` unset:

```sh
COCONUTS_COMPANY=/path/to/company.json scripts/exact-own-id.sh linux
```

See [the company of a deployment](company.md) for what belongs in that file. Live pairing needs a supported Mac host on that deployment's relay. Live pairing on the Linux client has not been verified.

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

## Sync a company

The Linux service can use the Python company helper. From the checkout root, install the helper in the service's state directory:

```sh
data="${XDG_STATE_HOME:-$HOME/.local/state}/coconuts"
uv venv --python /usr/bin/python3 "$data/team-venv"
uv pip install --python "$data/team-venv/bin/python" -r linux/requirements.txt
"$data/team-venv/bin/python" scripts/team.py --data-dir "$data" build
```

Use a [deployment company file](company.md) with a reachable HTTPS relay. With the service running, `python3 scripts/team.py --data-dir "$data" create --name "Example Team"` creates a company. Replace `create --name "Example Team"` with `join` to join an existing company using an invite link on standard input.

The Linux helper uses the service's existing periodic sync. Run `python3 scripts/team.py --data-dir "$data" sync` to sync immediately. The relay sidecar for pairing clients is still Mac-only.
