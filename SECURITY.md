# Security policy

## Reporting

Do not publish unredacted credentials, session secrets, private keys, or provider stream keys in an issue. Report security concerns privately to the repository maintainer using the private reporting mechanism configured in the GitHub repository.

## Deployment requirements

- Terminate public HTTPS at Caddy. The StreamHub web server is intended to bind to `127.0.0.1` only.
- Keep the MediaMTX API and internal RTMP/RTSP relay ports private.
- Run web and relay processes as the dedicated unprivileged `streamhub` user.
- Keep root-owned helpers and sudoers configuration non-writable by the service account.
- Restrict `/etc/streamhub/state.json`, `/etc/streamhub/session.secret`, and TLS private keys.
- Use a unique password and keep server packages, Caddy, MediaMTX, and Debian security updates maintained. The current app has no built-in login rate limiter; use host-level intrusion controls and monitor failed authentication attempts.
- Treat third-party destination URLs and stream keys as credentials.

## Scope

The project is a self-hosted streaming relay control panel. A report should include the affected version, deployment layout, relevant logs with secrets redacted, and a reproducible description.
