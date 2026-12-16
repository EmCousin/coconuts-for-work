#!/usr/bin/env python3
"""Build, install, and inspect the sidecar that connects this host to the relay.

The sidecar (scripts/tunnel-sidecar.swift) runs as the LaunchAgent `<mac.label_prefix>.tunnel` of the company file
(docs/company.md). It forwards each iPhone request from the relay to the backend's loopback listener on
127.0.0.1:8961. See docs/relay-transport.md.
"""
from pathlib import Path
import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile

from host import (DEFAULT_DATA, ROOT, TUNNEL_LABEL, TUNNEL_PORT, deployment, private_directory, refuse_example,
                  write_agent)
from push import build_encryption, compile_swift

LABEL = TUNNEL_LABEL
# Coconut.app runs its own signed sidecar with this login item. Its `coconut` tool names that binary in COCONUT_SIDECAR.
APP_LABEL = deployment()['label_prefix'] + '.relay'
# The relay of the company file. A Mac with a saved route keeps the relay of that route (saved_relay).
RELAY_URL = deployment()['relay']
SOURCES = [ROOT / 'scripts/tunnel-sidecar.swift', ROOT / 'tunnel/Noise.swift', ROOT / 'tunnel/TunnelFrames.swift',
           ROOT / 'scripts/tunnel-events.swift']


def tunnel_directory(data_dir: Path) -> Path:
    directory = data_dir.resolve() / 'tunnel'
    if directory.is_symlink():
        raise SystemExit('The tunnel directory must not be a symbolic link.')
    private_directory(directory)
    return directory


def compile_sidecar(data_dir: Path) -> bool:
    """Compile the sidecar into <data>/tunnel when its sources changed. Return True when it compiled."""
    directory = tunnel_directory(data_dir)
    return compile_swift(SOURCES, directory / 'tunnel-sidecar', directory / 'sidecar.sha256')


def app_sidecar() -> Path | None:
    value = os.environ.get('COCONUT_SIDECAR')
    return Path(value) if value else None


def portable_python(data_dir: Path) -> Path | None:
    python = data_dir.resolve() / 'tunnel-venv/bin/python'
    return python if sys.platform == 'linux' or python.is_file() else None


def build(data_dir: Path) -> Path:
    if app_sidecar() is not None:
        tunnel_directory(data_dir)
        return app_sidecar()
    python = portable_python(data_dir)
    if python is not None:
        source = ROOT / 'scripts/portable_tunnel.py'
        if not python.is_file() or subprocess.run(
                [str(python), str(source), '--help'],
                capture_output=True).returncode:
            raise SystemExit('Install the relay host dependencies in <data>/tunnel-venv (docs/linux.md).')
        directory = tunnel_directory(data_dir)
        target = directory / 'tunnel-sidecar'
        command = shlex.join([str(python), '-u', str(source)])
        with tempfile.NamedTemporaryFile(mode='w', dir=directory, delete=False) as helper:
            pending = Path(helper.name)
            try:
                helper.write(f'#!/bin/sh\nexec {command} "$@"\n')
                helper.flush()
                pending.chmod(0o700)
                pending.replace(target)
            finally:
                pending.unlink(missing_ok=True)
        (directory / 'sidecar.sha256').unlink(missing_ok=True)
        return target
    compile_sidecar(data_dir)
    return data_dir.resolve() / 'tunnel/tunnel-sidecar'


def setup(data_dir: Path, relay: str) -> dict:
    """Create this Mac's identity key and register its route with the relay, once for each relay."""
    result = subprocess.run([str(build(data_dir)), 'setup', '--data-dir', str(data_dir.resolve()), '--relay', relay],
                            check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def agent_path() -> Path:
    return Path.home() / 'Library/LaunchAgents' / f'{LABEL}.plist'


def launchctl(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(['launchctl', *arguments], check=False, capture_output=True, text=True)


def uninstalled_marker(data_dir: Path) -> Path:
    """`tunnel.py uninstall` writes this file. Without it, a sidecar that is not loaded failed to install."""
    return data_dir.resolve() / 'tunnel/uninstalled'


def install(data_dir: Path, relay: str) -> None:
    refuse_example('The LaunchAgent of the tunnel')
    data_dir = data_dir.resolve()
    uninstalled_marker(data_dir).unlink(missing_ok=True)
    route = setup(data_dir, relay)
    logs = data_dir / 'logs'
    private_directory(logs)
    path = agent_path()
    if path.is_symlink():
        raise SystemExit('The LaunchAgent file must not be a symbolic link.')
    payload = {
        'Label': LABEL,
        'ProgramArguments': [str(data_dir / 'tunnel/tunnel-sidecar'), 'run', '--data-dir', str(data_dir),
                             '--backend', f'127.0.0.1:{TUNNEL_PORT}'],
        'RunAtLoad': True, 'KeepAlive': True, 'ThrottleInterval': 5, 'ProcessType': 'Interactive',
        'StandardOutPath': str(logs / 'tunnel.log'), 'StandardErrorPath': str(logs / 'tunnel-error.log'),
    }
    # Replace an earlier copy, so a rebuilt binary or a new relay takes effect.
    launchctl('bootout', f'gui/{os.getuid()}/{LABEL}')
    path.parent.mkdir(parents=True, exist_ok=True)
    write_agent(path, payload)
    if launchctl('bootstrap', f'gui/{os.getuid()}', str(path)).returncode:
        raise SystemExit(f'The service file exists at {path}, but launchctl did not start it.')
    print(f'Installed {LABEL}. This Mac uses route {route["route"][:8]}… on {route["relay"]}.')


def loaded() -> bool:
    return launchctl('print', f'gui/{os.getuid()}/{LABEL}').returncode == 0


def saved_relay(data_dir: Path) -> str | None:
    """Return the relay of the saved route. The paired phones connect to that relay and route."""
    try:
        relay = json.loads((data_dir.resolve() / 'tunnel/route.json').read_text())['relay']
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return relay if isinstance(relay, str) and relay else None


def rebuild(data_dir: Path) -> None:
    """The deploy step: rebuild an installed sidecar when its sources changed, and restart it.

    The relay is the only way from the phone to this Mac, so a Mac without the loaded sidecar gets it now, also after an
    install that failed. A repair keeps the saved relay, so the paired phones keep their route. Only a sidecar that
    `tunnel.py uninstall` removed stays removed.
    """
    if app_sidecar() is not None:
        app_rebuild(data_dir)
        return
    if sys.platform == 'linux':
        build(data_dir)
        print('Installed the relay host. Restart the Coconuts service to load it.')
        return
    if not loaded():
        if uninstalled_marker(data_dir).is_file():
            print('The tunnel sidecar is uninstalled. Nothing to rebuild.')
            return
        install(data_dir, saved_relay(data_dir) or RELAY_URL)
        return
    if portable_python(data_dir) is not None:
        build(data_dir)
    elif not compile_sidecar(data_dir):
        print('The tunnel sidecar is up to date.')
        return
    if launchctl('kickstart', '-k', f'gui/{os.getuid()}/{LABEL}').returncode:
        # Without the receipt, the next rebuild compiles and restarts again, instead of reporting an old process as current.
        (data_dir.resolve() / 'tunnel/sidecar.sha256').unlink(missing_ok=True)
        raise SystemExit('The tunnel sidecar was rebuilt, but launchctl did not restart it.')
    print('Rebuilt and restarted the tunnel sidecar.')


def app_rebuild(data_dir: Path) -> None:
    """The deploy step under Coconut.app: register a route once, then restart the login item with the app's sidecar.

    The app replaces its sidecar with each app update, so nothing compiles here.
    """
    register(data_dir)
    if launchctl('kickstart', '-k', f'gui/{os.getuid()}/{APP_LABEL}').returncode:
        raise SystemExit(f'launchctl did not restart {APP_LABEL}. Open Coconut.app and turn on Start at Login.')
    print('Restarted the tunnel sidecar of Coconut.app.')


def register(data_dir: Path, relay: str = RELAY_URL) -> None:
    """Register a route with the relay once."""
    if not (data_dir.resolve() / 'tunnel/route.json').is_file():
        setup(data_dir, saved_relay(data_dir) or relay)


def route(data_dir: Path, relay: str = RELAY_URL) -> None:
    """Register a route with the relay once. `coconuts settings phones on` runs this. It also gives the Mac the
    sender key of its notifications (`<data>/push/sender.key`, backend/coconut/team_phone_push.py). `relay` is for a
    relay on this Mac, in a test or a preview."""
    if (data_dir.resolve() / 'tunnel/route.json').is_file() and app_sidecar() is None and portable_python(data_dir):
        build(data_dir)
    register(data_dir, relay)
    if app_sidecar() is None and portable_python(data_dir):
        return
    try:
        build_encryption(data_dir.resolve() / 'push')
    except (OSError, subprocess.SubprocessError, SystemExit):
        print('The phones work without notifications: Coconuts could not build its notification helper. Install the '
              'Command Line Tools (xcode-select --install), then run coconuts settings phones on again.')


def uninstall(data_dir: Path) -> None:
    launchctl('bootout', f'gui/{os.getuid()}/{LABEL}')
    agent_path().unlink(missing_ok=True)
    tunnel_directory(data_dir)
    uninstalled_marker(data_dir).write_text('')
    print(f'Removed {LABEL}. The identity key and route stay in the tunnel directory.')


def status(data_dir: Path) -> dict:
    """Return the sidecar's last status, or {'state': 'not_installed'} without a route."""
    directory = data_dir.resolve() / 'tunnel'
    if not (directory / 'route.json').is_file():
        return {'state': 'not_installed'}
    try:
        return json.loads((directory / 'status.json').read_text())
    except (OSError, ValueError):
        return {'state': 'stopped'}


def main() -> None:
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['build', 'rebuild', 'route', 'install', 'uninstall', 'status'])
    parser.add_argument('--data-dir', type=Path, default=DEFAULT_DATA)
    parser.add_argument('--relay', default=RELAY_URL)
    args = parser.parse_args()
    if sys.platform == 'linux' and args.command in ('install', 'uninstall'):
        parser.error('On Linux, manage the Coconuts service with systemctl --user (docs/linux.md).')
    try:
        if args.command == 'build':
            print(build(args.data_dir))
        elif args.command == 'rebuild':
            rebuild(args.data_dir)
        elif args.command == 'route':
            route(args.data_dir, args.relay)
        elif args.command == 'install':
            install(args.data_dir, args.relay)
        elif args.command == 'uninstall':
            uninstall(args.data_dir)
        else:
            print(json.dumps(status(args.data_dir), indent=2))
    except subprocess.CalledProcessError as error:
        sys.exit(error.stderr.strip() if isinstance(error.stderr, str) and error.stderr else
                 'The relay host did not build or start. See its error output.')


if __name__ == '__main__':
    main()
