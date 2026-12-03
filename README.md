# StreamHub · Sakura Afterhours

A self-hosted streaming relay control panel with a Sakura-inspired translucent pink interface, animated blossom background, individual character artwork, per-destination controls, and a MediaMTX/FFmpeg relay backend.
![StreamHub Dashboard](streamhub-dashboard.png)
**This repository is intentionally delivered as source code and deployment components, not as a one-command installer.** A server administrator is expected to understand Debian service management, DNS/TLS, network exposure, Unix permissions, and MediaMTX configuration before deploying it.

## What is included

- Python web control panel (`src/app.py`) with password login, destination CRUD, bulk pause/enable, portrait selection, stream-key rotation, and health/status routes.
- FFmpeg relay supervisor (`src/supervisor.py`) for SRT and RTSP outputs.
- MediaMTX native RTMP/RTMPS forwarding configuration generator.
- 25 separate destination portrait files plus seven independent banner-only portraits and interface artwork in `assets/`.
- systemd unit templates, Caddy examples, restricted sudo configuration, certificate synchronization, and manual operating documentation.

The seven `top-girl-*.webp` portraits are used by the page header. They are not in the destination portrait registry. Destination cards and the portrait picker use the 25 distinct `sakura-destination-*.webp` files. The original collage sheets are deliberately not shipped as destination artwork.

## Capabilities and boundaries

- Up to 15 saved destinations at a time; 25 distinct destination portraits are available in the picker.
- Each destination can be enabled, paused, edited, or permanently deleted. Deletion removes it from persistent state and applies the updated forwarding configuration.
- RTMP/RTMPS forwarding is handled natively by MediaMTX. SRT and RTSP outputs are relayed by FFmpeg.
- A destination requires a valid output URL and, for RTMP/RTMPS, a separate stream key. Provider-specific ingest URLs and keys must be obtained from the provider by the server owner; this project does not implement private provider APIs or create stream keys for third-party services.
- The dashboard is bound to loopback and expects Caddy to provide public HTTPS.

## Repository layout

```text
assets/                 WebP portraits and decorative UI artwork
src/app.py              Web application and authenticated destination API
src/supervisor.py       Non-RTMP relay supervisor
tools/                  State provisioning, password rotation, MediaMTX config rendering, checks
config/                 Environment-file example
deploy/bin/             Root-owned helper programs (not installers)
deploy/caddy/           Caddy site example
deploy/systemd/         systemd unit and timer templates
deploy/sudoers.d/       Restricted sudo rule
docs/                   Deployment and operations manuals
tests/                  Repository integrity tests
```

## Professional deployment

Read [`docs/INSTALLATION.md`](docs/INSTALLATION.md) from beginning to end. It is a manual Debian deployment procedure with explicit ownership, TLS, firewall, service, and validation steps. No single-file `.sh` installer is included.

After deployment, use [`docs/OPERATIONS.md`](docs/OPERATIONS.md) for destination management, service inspection, backup, updates, and recovery.

## Validation

On a workstation with Python 3.10+:

```bash
python3 -m py_compile src/app.py src/supervisor.py tools/provision_state.py tools/change_admin_password.py tools/render_mediamtx.py tools/verify_repo.py
python3 -m unittest discover -s tests -v
python3 tools/verify_repo.py
```

These checks validate source syntax, artwork inventory, header/destination asset separation, and required destination deletion code. They do not replace a live deployment test against your domain, Caddy certificate, MediaMTX binary, and streaming providers.

## Security notes

- Never commit `/etc/streamhub/state.json`, session secrets, TLS private keys, destination keys, or generated credentials.
- Keep ports `8095`, `9997`, `1935`, and `8554` bound to loopback. Public ingress should be limited to HTTPS through Caddy and the RTMPS port you intentionally expose.
- Keep `/usr/local/sbin/streamhub-apply`, the sudoers rule, systemd units, and TLS directory root-owned.
- Use a unique long dashboard password and rotate it after handing access to another administrator.
- See [`SECURITY.md`](SECURITY.md) before exposing a production service.

## Licensing and artwork

The repository is marked **All Rights Reserved** pending an explicit open-source license decision by the project owner. The artwork files are bundled as application assets; check the provenance and usage rights of any separately supplied art before making the repository public.

## Publish to GitHub

Create an empty GitHub repository first. From the extracted project directory, commit and push the reviewed tree:

```bash
git init -b main
git add .
git status --short
git commit -m "Publish StreamHub Sakura source"
git remote add origin https://github.com/OWNER/streamhub-sakura.git
git push -u origin main
```

Review the `LICENSE` and `ASSET_NOTES.md` before making the repository public. The current license file is proprietary and does not grant third-party reuse.

---

## 💗 Follow CryptoDakini

Subscribe to my YouTube channel for updates, streaming content and more!

[![YouTube](https://img.shields.io/badge/YouTube-Subscribe-FF0033?style=for-the-badge&logo=youtube&logoColor=white)](https://youtube.com/@cryptodakini)

**Created with love by CryptoDakini** 🌸
