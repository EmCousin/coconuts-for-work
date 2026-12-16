"""The relay sidecar of this Mac, as a child of its service (team_phones.py).

While the setting `team-phones` is on, the service starts the sidecar (scripts/tunnel-sidecar.swift) with `run`, so
the phones of the members reach the tunnel listener. It needs no app and no login item: launchd starts the service,
and the service starts the sidecar. The binary is the one of Coconut.app in COCONUT_SIDECAR (Launch.service), or the
one that scripts/tunnel.py compiled into <data>/tunnel. A sidecar that exits starts again after RESTART_SECONDS.

The service writes the process ID of the sidecar into <data>/tunnel/sidecar.pid. A service that launchd killed
leaves its sidecar running, so each start of the service stops a sidecar of that file first (stop_left),
also with the setting off. `coconuts settings phones on|off` reads <data>/tunnel/status.json of the sidecar and
process.json of the service to check the result.
"""
from __future__ import annotations

import logging
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

PID_FILE = 'sidecar.pid'
RESTART_SECONDS = 5


def binary(root: Path) -> Path | None:
    for path in (os.environ.get('COCONUT_SIDECAR'), root / 'tunnel' / 'tunnel-sidecar'):
        if path and Path(path).is_file() and os.access(path, os.X_OK):
            return Path(path)
    return None


def stop_left(root) -> None:
    """Stop the sidecar that an earlier service of this data folder started and left running."""
    path = Path(root) / 'tunnel' / PID_FILE
    try:
        pid = int(path.read_text())
    except (OSError, ValueError):
        return
    def ours():
        # A process ID can belong to another program after a restart of the Mac, or to the sidecar of another
        # installation: its arguments must name this data folder, as RelaySidecar.start gives them.
        try:
            words = subprocess.run(['ps', '-ww', '-o', 'args=', '-p', str(pid)], capture_output=True, text=True,
                                   timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return False
        return any(f'{name} run --data-dir {Path(root)} --backend ' in words
                   for name in ('tunnel-sidecar', 'portable_tunnel.py'))

    if ours():
        try:
            os.kill(pid, signal.SIGTERM)
            for _ in range(50):
                time.sleep(0.1)
                os.kill(pid, 0)
            if ours():
                os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            log.warning('coconut.team_phones: the sidecar %d of an earlier service did not stop.', pid)
    path.unlink(missing_ok=True)


class RelaySidecar:
    """The sidecar child of one service."""

    def __init__(self, root, port: int):
        self.root, self.port = Path(root), port
        self.stopping = threading.Event()
        self.process: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None

    def start(self) -> str | None:
        """Start the sidecar and its watch thread. Return why it cannot run, or None."""
        program = binary(self.root)
        if program is None:
            return 'This Mac has no relay sidecar. Update Coconut.app.'
        if not (self.root / 'tunnel' / 'route.json').is_file():
            return 'This Mac has no relay route. Run coconuts settings phones on.'
        logs = self.root / 'logs'
        logs.mkdir(mode=0o700, exist_ok=True)
        arguments = [str(program), 'run', '--data-dir', str(self.root), '--backend', f'127.0.0.1:{self.port}']
        self.thread = threading.Thread(target=self._run, args=(arguments, logs), name='relay-sidecar', daemon=True)
        self.thread.start()
        return None

    def _run(self, arguments: list[str], logs: Path) -> None:
        while not self.stopping.is_set():
            with open(logs / 'tunnel.log', 'ab') as output, open(logs / 'tunnel-error.log', 'ab') as errors:
                try:
                    self.process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=output,
                                                    stderr=errors, cwd=self.root)
                except OSError:
                    log.exception('coconut.team_phones: the relay sidecar did not start.')
                    self.process = None
            if self.process is not None:
                (self.root / 'tunnel' / PID_FILE).write_text(str(self.process.pid))
                if self.stopping.is_set():
                    # close() came between the check and the start.
                    self.process.terminate()
                code = self.process.wait()
                if not self.stopping.is_set():
                    log.warning('coconut.team_phones: the relay sidecar stopped with %s. It starts again.', code)
            self.stopping.wait(RESTART_SECONDS)

    def close(self) -> None:
        self.stopping.set()
        process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        (self.root / 'tunnel' / PID_FILE).unlink(missing_ok=True)
        if self.thread is not None:
            self.thread.join(timeout=2)
