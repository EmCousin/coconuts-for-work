#!/usr/bin/env python3
"""Start or remove the local Coconuts service from Finder."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

import deploy
import host


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".runtime/host"


def run(arguments: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(arguments, cwd=ROOT, check=True, **kwargs)


def start() -> None:
    if not (DATA / "credentials.json").is_file():
        if any(os.environ.get(key) for key in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY")):
            run([sys.executable, "scripts/host.py", "save-model-access"])
        else:
            print("No saved model key. Configure a local endpoint or save model access before sending work.")
    run([sys.executable, "scripts/host.py", "start"])


def uninstall(confirmed: bool = False) -> None:
    """Remove the data of Coconuts. `confirmed` skips the question: `Coconut.app --remove` runs this without a person."""
    if host.login_item_loaded():
        # The login item would start the service again on an empty data folder.
        raise SystemExit("Coconut.app runs this service. Remove it with: pkill -x Coconut; "
                         "open -g /Applications/Coconut.app --args --remove")
    run([sys.executable, "scripts/cleanup.py"])
    print("This removes the companies of this Mac, their keys, the agents of this Mac and their pages stored in the local "
          "runtime. The folders of the agents stay.")
    if not confirmed and input("Type DELETE to continue: ").strip() != "DELETE":
        print("The local runtime remains installed.")
        return
    run([sys.executable, "scripts/cleanup.py", "--yes"])
    # An install keeps its skill folders read-only (deploy.SKILL_FOLDER_MODE). Make them writable, so they can go.
    deploy.lock_skills(ROOT, locked=False)
    print("Delete the Coconut folder to remove its source and build files.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["start", "uninstall"])
    parser.add_argument("--yes", action="store_true", help="With uninstall: remove without the question.")
    args = parser.parse_args()
    try:
        if args.command == "uninstall":
            uninstall(confirmed=args.yes)
        else:
            start()
    except subprocess.CalledProcessError as error:
        raise SystemExit(f"The Coconuts command stopped with exit code {error.returncode}.") from None


if __name__ == "__main__":
    main()
