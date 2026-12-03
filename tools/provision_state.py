#!/usr/bin/env python3
"""Initialize StreamHub's persistent state file without deploying system services."""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

ITERATIONS = 310_000


def encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def password_record(password: str) -> dict[str, object]:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS, 32)
    return {"salt": encode(salt), "digest": encode(digest), "iterations": ITERATIONS}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", required=True, help="Public DNS name used by Caddy and RTMPS")
    parser.add_argument("--username", default="admin", help="Initial dashboard username (default: admin)")
    parser.add_argument("--state-file", type=Path, default=Path("/etc/streamhub/state.json"))
    args = parser.parse_args()

    if not re.fullmatch(r"[A-Za-z0-9.-]+", args.domain):
        parser.error("domain may contain only letters, digits, dots, and hyphens")
    if not args.username.strip() or len(args.username) > 64:
        parser.error("username must be between 1 and 64 characters")
    if args.state_file.exists():
        print(f"Refusing to overwrite existing state: {args.state_file}", file=sys.stderr)
        return 2

    first = getpass.getpass("Choose dashboard password (minimum 16 characters): ")
    second = getpass.getpass("Repeat dashboard password: ")
    if first != second:
        print("Passwords did not match.", file=sys.stderr)
        return 2
    if len(first) < 16:
        print("Use at least 16 characters for the initial password.", file=sys.stderr)
        return 2

    state = {
        "version": 5,
        "admin_user": args.username.strip(),
        "admin_hash": password_record(first),
        "stream_key": secrets.token_hex(20),
        "host": args.domain,
        "destinations": [],
    }
    args.state_file.parent.mkdir(parents=True, exist_ok=True)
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

    print(f"Initialized: {args.state_file}")
    print("Dashboard username:", state["admin_user"])
    print("Initial OBS stream key:", state["stream_key"])
    print("Store the stream key in your password manager; it will also appear in the dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
