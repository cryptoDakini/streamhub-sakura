# Architecture

```text
OBS / encoder
   |
   | RTMPS :1936
   v
MediaMTX
   |-- RTMP/RTMPS native forwarders --> configured destinations
   |
   | RTSP :8554 (loopback only)
   v
FFmpeg supervisor
   |-- SRT outputs
   `-- RTSP outputs

Browser -- HTTPS --> Caddy -- HTTP loopback :8095 --> StreamHub web panel
                                      |
                                      | writes state.json and pending config
                                      v
                                sudo fixed helper
                                      |
                                      v
                              MediaMTX YAML reload
```

## Process responsibilities

### Web panel (`src/app.py`)

- Uses the Python standard library HTTP server; no third-party Python package is required.
- Binds to `127.0.0.1` and expects Caddy to provide HTTPS.
- Stores persistent credentials and destinations in `/etc/streamhub/state.json`.
- Uses PBKDF2-HMAC-SHA256 password verification and a signed, expiring session token.
- Provides destination create, update, enable/disable, bulk enable/pause, and delete actions.
- Writes a pending MediaMTX configuration and calls only the restricted `streamhub-apply` helper for privileged config replacement.

### MediaMTX

- Accepts RTMPS ingest on TCP `1936`.
- Exposes the API at `127.0.0.1:9997` only.
- Uses loopback RTMP (`1935`) and RTSP (`8554`) for internal relaying.
- Performs native forwarding for enabled RTMP/RTMPS outputs.

### FFmpeg supervisor (`src/supervisor.py`)

- Polls MediaMTX path status.
- Starts FFmpeg for enabled SRT/RTSP routes when the source is online.
- Stops child processes for paused or deleted destinations.
- Reconnects after transient child process failures and records redacted status details.

### Artwork registry

- Seven `top-girl-*` images are exclusively the header character row.
- Twenty-five `sakura-destination-*` images form the selectable destination portrait pool.
- Remaining assets are decorative artwork and UI controls.

## Persistent versus deploy-time files

| Path | Purpose | Owner / access |
|---|---|---|
| `/opt/streamhub/` | Runtime Python source and WebP art | `root:root`, read-only to service |
| `/etc/streamhub/state.json` | Admin hash, ingest key, destination URLs/keys | `streamhub:streamhub`, `0660` |
| `/etc/streamhub/session.secret` | Signing key for session tokens | `streamhub:streamhub`, `0640` |
| `/etc/streamhub/mediamtx.yml` | Active MediaMTX configuration | `streamhub:streamhub`, `0640` |
| `/etc/streamhub/tls/` | RTMPS certificate and private key | `root:streamhub`, directory `0750` |
| `/usr/local/sbin/streamhub-apply` | Fixed privileged config commit helper | `root:root`, `0755` |
| `/etc/sudoers.d/streamhub` | Allows only the fixed helper | `root:root`, `0440` |
