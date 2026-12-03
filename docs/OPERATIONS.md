# Operations handbook

## Dashboard access

Open the configured HTTPS hostname and sign in with the provisioned administrator account. The dashboard session cookie is HttpOnly, Secure, and SameSite=Strict; the web process itself listens on loopback only.

Use a password manager for the administrator password and OBS ingest key. Do not share `/etc/streamhub/state.json`: it contains third-party destination stream keys.

## Add a destination

1. Obtain the target's ingest URL and stream key from its official creator/live-stream dashboard.
2. Add a new destination in StreamHub.
3. Give it a recognizable display name and platform label.
4. Enter the server URL. For RTMP/RTMPS, put the server URL and stream key in their separate fields. For SRT/RTSP, use the full provider endpoint in the URL field.
5. Select an unused portrait from the 25-image destination library. The picker rejects a portrait already assigned to another destination.
6. Save and verify that the route appears in the dashboard.
7. Enable the route only when ready to forward.

RTMP/RTMPS outputs are configured as native MediaMTX forwards. SRT and RTSP outputs are managed by `src/supervisor.py` through FFmpeg. Codec compatibility and provider requirements are service-specific; perform a private test before relying on a new route.

## Pause, enable, edit, and delete

- **Pause** disables forwarding while preserving the saved destination and its portrait.
- **Enable** restores forwarding using the saved endpoint.
- **Enable all / Pause all** applies to every saved destination.
- **Customize** edits the endpoint, stream key, display name, platform label, or destination portrait.
- **Delete** permanently removes the destination from persistent state. The API applies the new MediaMTX configuration and the relay supervisor stops removed FFmpeg children.

Deleting a route is not the same as pausing it. Confirm the destination name before deletion.

## Service status and logs

```bash
systemctl status mediamtx streamhub-web streamhub-supervisor --no-pager
journalctl -u mediamtx -n 100 --no-pager
journalctl -u streamhub-web -n 100 --no-pager
journalctl -u streamhub-supervisor -n 100 --no-pager
journalctl -u streamhub-caddy-sync.service -n 60 --no-pager
```

Local probes:

```bash
curl --fail http://127.0.0.1:8095/healthz
curl --fail http://127.0.0.1:9997/v3/info
ss -lntp
```

The destination status API is available only to an authenticated dashboard session at `/api/status`. Avoid posting unredacted logs publicly: relay error details are redacted, but third-party URLs or hostnames may still appear.

## Backup and restore

Back up the following together:

- `/etc/streamhub/state.json` (destination URLs, stream keys, admin password hash, and ingest key)
- `/etc/streamhub/session.secret` (invalidates or preserves sessions depending on restore)
- `/etc/streamhub/mediamtx.yml`
- `/etc/streamhub/tls/` (private key; encrypt backups)
- `/opt/streamhub/` (deployed application and assets)
- `/etc/caddy/Caddyfile`

Store backups encrypted and access-controlled. A restore should preserve the original ownership/modes, then run MediaMTX validation and service smoke tests before allowing a live broadcast.

## Rotate the dashboard password

The current dashboard does not display a password-settings form. Use the supplied maintenance tool as the service account; it updates only `admin_hash`, preserving destination records and the OBS ingest key:

```bash
sudo -u streamhub python3 /opt/src/streamhub-sakura/tools/change_admin_password.py \
  --state-file /etc/streamhub/state.json
```

The tool prompts twice, requires at least 16 characters, uses a fresh salt and PBKDF2-HMAC-SHA256, and atomically replaces the state file. Back up state before administrative credential maintenance.

## Renewed Caddy certificate

The `streamhub-caddy-sync.timer` checks Caddy's certificate store every ten minutes and restarts MediaMTX only when the certificate or key changes. Inspect it with:

```bash
systemctl list-timers streamhub-caddy-sync.timer
systemctl start streamhub-caddy-sync.service
journalctl -u streamhub-caddy-sync.service -n 60 --no-pager
```

If the sync fails, check that Caddy issued a certificate for the exact hostname and that the domain in `/etc/streamhub/streamhub.env` matches the certificate SAN.

## Updating the application

Never replace `/etc/streamhub/state.json` during a routine code update. Use the upgrade process in `docs/INSTALLATION.md`. Run repository tests before deployment, copy reviewed source and assets, compile both Python services, restart them, then verify dashboard, MediaMTX, and a private test route.

## Recovery principles

- If the web service is unavailable, inspect `journalctl -u streamhub-web` and verify state/asset permissions.
- If MediaMTX refuses to start, validate `/etc/streamhub/mediamtx.yml` and inspect TLS key permissions.
- If RTMP/RTMPS destinations fail, validate the exact provider endpoint and separate stream key.
- If SRT/RTSP destinations fail, inspect supervisor status and FFmpeg logs; verify codec and transport support at the target.
- Keep internal ports private. Do not solve reverse-proxy problems by binding the web application or MediaMTX API to `0.0.0.0`.
