#!/usr/bin/env python3
"""Render the MediaMTX configuration from /etc/streamhub/state.json."""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def yaml_quote(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def render(state: dict) -> str:
    stream = "live/" + str(state["stream_key"])
    lines = [
        "logLevel: info",
        "api: true",
        "apiAddress: 127.0.0.1:9997",
        "rtmp: true",
        "rtmpAddress: 127.0.0.1:1935",
        "rtmpEncryption: optional",
        "rtsp: true",
        "rtspTransports: [tcp]",
        "rtspAddress: 127.0.0.1:8554",
        "rtmpsAddress: :1936",
        "rtmpServerKey: '/etc/streamhub/tls/server.key'",
        "rtmpServerCert: '/etc/streamhub/tls/server.crt'",
        "hls: false",
        "webrtc: false",
        "srt: false",
        "moq: false",
        "paths:",
        f"  {yaml_quote(stream)}:",
        "    source: publisher",
        "    overridePublisher: false",
    ]
    native = []
    for destination in state.get("destinations", []):
        if not destination.get("enabled", True):
            continue
        url = str(destination.get("url", "")).strip()
        key = str(destination.get("key", "")).strip()
        if url.startswith(("rtmp://", "rtmps://")) and key:
            native.append(url.rstrip("/") + "#" + key)
    if native:
        lines.append("    forward:")
        lines.extend(f"      - dest: {yaml_quote(target)}" for target in native)
    lines.extend([
        "    # RTMP/RTMPS outputs are natively forwarded by MediaMTX.",
        "    # SRT/RTSP outputs are handled by the FFmpeg supervisor.",
    ])
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", type=Path, default=Path("/etc/streamhub/state.json"))
    parser.add_argument("--output", type=Path, default=Path("/etc/streamhub/mediamtx.yml"))
    args = parser.parse_args()
    state = json.loads(args.state_file.read_text(encoding="utf-8"))
    if not state.get("stream_key"):
        parser.error("state file has no stream_key")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(state), encoding="utf-8")
    print(f"Rendered {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
