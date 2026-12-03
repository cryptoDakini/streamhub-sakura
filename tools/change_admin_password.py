#!/usr/bin/env python3
"""Change the StreamHub dashboard password without replacing destinations or stream keys."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import tempfile
from pathlib import Path

try:
    from .provision_state import password_record
except ImportError:  # Direct execution from the tools directory.
    from provision_state import password_record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", type=Path, default=Path("/etc/streamhub/state.json"))
    args = parser.parse_args()
    if not args.state_file.is_file():
        parser.error(f"state file not found: {args.state_file}")
    state = json.loads(args.state_file.read_text(encoding="utf-8"))
    first = getpass.getpass("New dashboard password (minimum 16 characters): ")
    second = getpass.getpass("Repeat new dashboard password: ")
    if first != second:
        parser.error("passwords did not match")
    if len(first) < 16:
        parser.error("use at least 16 characters")
    state["admin_hash"] = password_record(first)
    fd, temp_name = tempfile.mkstemp(prefix=".state.", dir=str(args.state_file.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temp_name, 0o660)
        os.replace(temp_name, args.state_file)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
    print("Dashboard password updated; destinations and OBS stream key were preserved.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
