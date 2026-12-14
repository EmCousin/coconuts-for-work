# Find why Coconuts does not work

Start with `coconuts status`, by the full path of the command (`references/cli.md`). Read the `Service` and `Relay` lines. Then use the section for the first line that is not healthy. Coconut.app has no window, so this command is the only view of the state.

## The service

The `Service` line shows the state and the install folder, for example `Service: running (/Users/name/Coconut)`.

| State | Meaning | What to do |
|---|---|---|
| `running` | The service answers its health check. | Nothing. |
| `starting` | The process runs, but the health check does not answer yet. | Wait. A start can take minutes on a large database. Then read `error.log`. |
| `stopped` | No service process runs. | See "The service is stopped". |
| `not installed` | The install folder has no Coconuts. | Run the setup: send the install command without a code, or open Coconut.app and choose **Set Up** in its alert. |

### The service is stopped

The service runs as a login item of Coconut.app.

1. Make sure that Coconut.app runs: `open -g /Applications/Coconut.app`.
2. If `Last update error:` asks to allow Coconuts in Login Items, or Coconuts is off there, the person must allow Coconuts in **System Settings → General → Login Items**. You cannot do this for the person.
3. Read `error.log` and `service.log`.

## The relay

The phone reaches the Mac only through the relay. The relay runs only while the phones of the members are on (`coconuts settings phones on`). The relay sidecar keeps an outgoing connection, so the Mac needs no VPN and no open port.

| State | Meaning |
|---|---|
| `connected` | The phone can reach the Mac. |
| `connecting`, `starting` | The sidecar connects now. Wait a minute. |
| `offline` | The sidecar cannot reach the relay. Check the internet connection of the Mac. |
| `stopped` | The sidecar does not run. Make sure that Coconut.app runs and that Coconuts is on in System Settings → General → Login Items. |
| `not installed` | This Mac has no relay route. `coconuts settings phones on` registers one. |

When the phone lost the Mac, find out why the connection ended:

1. Run `coconuts status`. The `Last relay disconnect` line shows the time and the cause of the last end of a connected relay socket, and the count of reconnects since the sidecar started.
2. Read `.runtime/host/tunnel/events.log`, and `events.log.1` for older events. Each line is one JSON event with a UTC time. Find the `disconnected` lines near the time of the problem. `cause` is `relay_closed`, `network_error`, `ping_timeout`, `wake`, `network_changed`, or `invalid_url`. `channel_close` lines with `by: mac` show a failed phone session, and `backend_unreachable` lines show that the sidecar could not reach the service.

Read `tunnel.log` and `tunnel-error.log` for more details.

## An update failed

`coconuts status` shows the error on the `Last update error` line. A failed update restores the earlier source, so Coconuts keeps running.

- "A managed source file changed": somebody edited a file in the install folder. Tell the person. Do not edit or delete files there.
- For other errors, run `coconuts update` once more. If it fails again, report the error to the person.

## Logs and data

All Coconuts data is in the install folder (default `~/Coconut`).

| Path in the install folder | Content |
|---|---|
| `.runtime/host/logs/service.log` | The output of the service. |
| `.runtime/host/logs/error.log` | The errors of the service. |
| `.runtime/host/logs/install-source.log`, `install-source.log.1` | The full output of each source install, with the traceback of a failure. |
| `.runtime/host/logs/tunnel.log`, `tunnel-error.log` | The relay sidecar. |
| `.runtime/host/tunnel/events.log`, `events.log.1` | The connection events of the relay sidecar, as JSON lines. |
| `.runtime/host/tunnel/status.json` | The state of the relay sidecar, with the last disconnect and its cause. |
| `.runtime/host/coconut.sqlite3` | The Coconuts database: the companies, the agents, the chats and the usage. |
| `skills/coconut` | This skill. |
