#!/usr/bin/env python3
"""Check StreamHub source/assets consistency before committing or deploying."""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
APP = ROOT / "src" / "app.py"
SUPERVISOR = ROOT / "src" / "supervisor.py"


def fail(message: str) -> None:
    print(f"FAIL: {message}", file=sys.stderr)
    raise SystemExit(1)


def main() -> int:
    app_text = APP.read_text(encoding="utf-8")
    supervisor_text = SUPERVISOR.read_text(encoding="utf-8")
    tree = ast.parse(app_text, filename=str(APP))
    registry_indices = None
    max_destinations = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "MAX_DESTINATIONS":
                    max_destinations = ast.literal_eval(node.value)
                if isinstance(target, ast.Name) and target.id == "CHANNEL_ART":
                    generator = node.value.args[0].generators[0]
                    registry_indices = ast.literal_eval(generator.iter)
    if max_destinations != 15:
        fail(f"expected MAX_DESTINATIONS=15, got {max_destinations!r}")
    if not isinstance(registry_indices, tuple) or len(registry_indices) != 25:
        fail("CHANNEL_ART must define 25 distinct destination portrait indices")
    if len(set(registry_indices)) != 25:
        fail("destination portrait registry contains duplicate indices")

    destination_files = [f"sakura-destination-{index:02d}.webp" for index in registry_indices]
    if len(set(destination_files)) != 25:
        fail("destination filenames are not unique")
    for filename in destination_files:
        path = ASSETS / filename
        if not path.is_file():
            fail(f"missing destination image: {filename}")
        data = path.read_bytes()
        if len(data) < 16 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            fail(f"not a valid WebP file: {filename}")

    header_files = [f"top-girl-{i}.webp" for i in range(1, 8)]
    for filename in header_files:
        path = ASSETS / filename
        if not path.is_file():
            fail(f"missing header-only image: {filename}")
        if filename in destination_files:
            fail(f"header portrait assigned to destinations: {filename}")

    static_refs = set(re.findall(r"(?<![A-Za-z0-9_-])([a-z][a-z0-9-]*\.webp)", app_text))
    for filename in sorted(static_refs):
        if not (ASSETS / filename).is_file():
            fail(f"missing static artwork reference: {filename}")

    if "def do_DELETE" not in app_text or "deleteDestination(this)" not in app_text:
        fail("destination delete UI/API route is missing")
    if "method:'DELETE'" not in app_text:
        fail("dashboard delete action is not wired to HTTP DELETE")
    if "stop_child(did)" not in supervisor_text or "if did not in wanted" not in supervisor_text:
        fail("supervisor does not stop relay processes for removed/disabled destinations")
    if "secure" not in app_text or "samesite" not in app_text:
        fail("session cookie security attributes are missing")

    # All checked-in WebP assets must be decodable at the container level (RIFF/WEBP signature).
    all_assets = sorted(ASSETS.glob("*.webp"))
    if len(all_assets) < 60:
        fail(f"expected full art pack; found only {len(all_assets)} WebP files")
    for path in all_assets:
        data = path.read_bytes()
        if len(data) < 16 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
            fail(f"invalid WebP asset: {path.name}")

    print(f"OK: {len(destination_files)} individual destination portraits")
    print(f"OK: {len(header_files)} header-only portraits kept separate")
    print(f"OK: {len(all_assets)} WebP asset signatures validated")
    print("OK: destination delete route and relay cleanup found")
    print("OK: secure session cookie settings found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
