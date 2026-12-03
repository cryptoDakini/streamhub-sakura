# Manual deployment guide (Debian)

This is an intentionally manual, administrator-level deployment. It does not run an installer, alter DNS, open firewall ports, register a Caddy site, create credentials, or enable services automatically. Perform each stage deliberately and keep a maintenance window available: MediaMTX restarts can interrupt a live broadcast.

## 0. Understand the deployment before touching the server

The application consists of three long-running services:

1. **Caddy** terminates public HTTPS and proxies the dashboard to `127.0.0.1:8095`.
2. **MediaMTX** accepts RTMPS ingest on TCP `1936`, exposes its API only on `127.0.0.1:9997`, and provides local RTMP/RTSP relay inputs for the supervisor.
3. **StreamHub web + supervisor** provide the authenticated control panel and FFmpeg relays.

The control panel is not a replacement for OBS or a provider account. The streaming encoder publishes to StreamHub; the administrator enters each target platform's own ingest URL and stream key in the dashboard.

## 1. Server prerequisites

Use a clean Debian 12 or Debian 13 x86-64 or ARM64 host with:

- A public IPv4 address (and a working IPv6 configuration if you publish an AAAA record).
- A DNS name such as `stream.example.com` whose A/AAAA records point to this host.
- Root or sudo access, SSH access, and a maintenance window.
- Enough network throughput for the incoming stream plus every outgoing relay.
- A supported MediaMTX release for the host architecture.

Do not proceed behind a carrier-grade NAT or firewall that cannot forward inbound TCP `80`, `443`, and `1936`.

## 2. Establish DNS and the firewall

Create DNS records before requesting a certificate. Confirm resolution from a workstation:

```bash
getent ahosts stream.example.com
```

Permit inbound TCP `22` (or your SSH port), `80`, `443`, and `1936`. Example with UFW (adjust SSH first so you do not lock yourself out):

```bash
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 1936/tcp
sudo ufw status verbose
```

Do **not** publish `8095`, `9997`, `1935`, or `8554` on the public interface. Those ports are internal control/relay ports in this layout.

## 3. Install operating-system dependencies

Refresh package metadata and install the required tools:

```bash
sudo apt-get update
sudo apt-get install --yes \
  ca-certificates curl git openssl python3 python3-venv \
  ffmpeg tar gzip coreutils procps sudo iproute2
```

Check versions and architecture:

```bash
python3 --version
ffmpeg -version | head -n 1
openssl version
uname -m
dpkg --print-architecture
```

Install Caddy from its official Debian package repository using Caddy's current installation documentation. Enable it, but do not publish the dashboard on a separate public port.

## 4. Retrieve and inspect the repository

Choose a GitHub repository URL you control and clone it into a source-management path separate from the runtime directory:

```bash
mkdir -p "$HOME/src"
git clone https://github.com/OWNER/streamhub-sakura.git "$HOME/src/streamhub-sakura"
cd "$HOME/src/streamhub-sakura"
```

Inspect the commit and working tree before installing files:

```bash
git status --short
git log -1 --oneline
git ls-files
```

Run the repository checks as an unprivileged user:

```bash
python3 -m py_compile src/app.py src/supervisor.py tools/provision_state.py tools/change_admin_password.py tools/render_mediamtx.py tools/verify_repo.py
python3 -m unittest discover -s tests -v
python3 tools/verify_repo.py
```

Do not copy any files from a working tree that contains unexpected modifications. After the tests pass, stage a read-only deployment checkout in `/opt/src` for use by the service account:

```bash
sudo install -d -o root -g root -m 0755 /opt/src/streamhub-sakura
git -C "$HOME/src/streamhub-sakura" archive HEAD | sudo tar -x -C /opt/src/streamhub-sakura
sudo chown -R root:root /opt/src/streamhub-sakura
sudo find /opt/src/streamhub-sakura -type d -exec chmod 0755 {} +
sudo find /opt/src/streamhub-sakura -type f -exec chmod 0644 {} +
```

## 5. Create the dedicated service identity and directory layout

Create a non-login service account. If it already exists from a previous deployment, inspect it instead of creating a duplicate:

```bash
getent passwd streamhub || sudo useradd --system --home /opt/streamhub --shell /usr/sbin/nologin streamhub
id streamhub
```

Create runtime directories with deliberate ownership:

```bash
sudo install -d -o root -g root -m 0755 /opt/streamhub
sudo install -d -o root -g root -m 0755 /opt/streamhub/assets
sudo install -d -o streamhub -g streamhub -m 0770 /etc/streamhub
sudo install -d -o streamhub -g streamhub -m 0750 /etc/streamhub/pids
sudo install -d -o root -g streamhub -m 0750 /etc/streamhub/tls
sudo install -d -o root -g root -m 0755 /usr/local/lib/streamhub
```

Keep runtime secrets and mutable state under `/etc/streamhub`, not in the Git checkout.

## 6. Deploy application source and artwork

Copy the reviewed files to the runtime location:

```bash
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/src/app.py /opt/streamhub/app.py
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/src/supervisor.py /opt/streamhub/supervisor.py
sudo cp -a /opt/src/streamhub-sakura/assets/. /opt/streamhub/assets/
sudo chown -R root:root /opt/streamhub
sudo find /opt/streamhub -type d -exec chmod 0755 {} +
sudo find /opt/streamhub -type f -exec chmod 0644 {} +
sudo chmod 0755 /opt/streamhub/app.py /opt/streamhub/supervisor.py
```

The app is intentionally configured to serve local files from `/opt/streamhub/assets`. Do not rename destination art files unless you also update `CHANNEL_ART` in `src/app.py` and rerun the integrity tests.

## 7. Install MediaMTX and verify its release checksum

This source release was built against MediaMTX `v1.21.1`. The version can be changed, but update and validate it in a controlled branch first.

Select the archive name for the actual host architecture:

```bash
case "$(dpkg --print-architecture)" in
  amd64) MTX_ARCH=amd64 ;;
  arm64) MTX_ARCH=arm64 ;;
  armhf) MTX_ARCH=armv7 ;;
  *) echo "Unsupported architecture" >&2; exit 1 ;;
esac
MTX_VERSION=v1.21.1
MTX_ARCHIVE="mediamtx_${MTX_VERSION}_linux_${MTX_ARCH}.tar.gz"
MTX_BASE="https://github.com/bluenviron/mediamtx/releases/download/${MTX_VERSION}"
```

Download the binary archive and the official checksum manifest into a temporary working folder. The first two variable assignments are repeated here so this block also works in a fresh terminal:

```bash
MTX_VERSION=v1.21.1
case "$(dpkg --print-architecture)" in
  amd64) MTX_ARCH=amd64 ;;
  arm64) MTX_ARCH=arm64 ;;
  armhf) MTX_ARCH=armv7 ;;
  *) echo "Unsupported architecture" >&2; exit 1 ;;
esac
MTX_ARCHIVE="mediamtx_${MTX_VERSION}_linux_${MTX_ARCH}.tar.gz"
MTX_BASE="https://github.com/bluenviron/mediamtx/releases/download/${MTX_VERSION}"
install -d -m 0700 "$HOME/mediamtx-download"
cd "$HOME/mediamtx-download"
curl --fail --location --retry 3 "$MTX_BASE/$MTX_ARCHIVE" --output "$MTX_ARCHIVE"
curl --fail --location --retry 3 "$MTX_BASE/checksums.sha256" --output checksums.sha256
```

Verify the archive against the release manifest; do not skip this step. Keep the terminal in `$HOME/mediamtx-download`:

```bash
MTX_VERSION=v1.21.1
case "$(dpkg --print-architecture)" in amd64) MTX_ARCH=amd64 ;; arm64) MTX_ARCH=arm64 ;; armhf) MTX_ARCH=armv7 ;; *) exit 1 ;; esac
MTX_ARCHIVE="mediamtx_${MTX_VERSION}_linux_${MTX_ARCH}.tar.gz"
EXPECTED="$(awk -v f="$MTX_ARCHIVE" '($2==f)||($2==("*" f)){print $1; exit}' checksums.sha256)"
test -n "$EXPECTED"
printf '%s  %s\n' "$EXPECTED" "$MTX_ARCHIVE" | sha256sum --check --strict
```

Extract and install only after the checksum succeeds. This block is also safe to run in a new terminal from the download directory:

```bash
MTX_VERSION=v1.21.1
case "$(dpkg --print-architecture)" in amd64) MTX_ARCH=amd64 ;; arm64) MTX_ARCH=arm64 ;; armhf) MTX_ARCH=armv7 ;; *) exit 1 ;; esac
MTX_ARCHIVE="mediamtx_${MTX_VERSION}_linux_${MTX_ARCH}.tar.gz"
tar -xzf "$MTX_ARCHIVE"
test -x ./mediamtx
sudo install -o root -g root -m 0755 ./mediamtx /usr/local/lib/streamhub/mediamtx
/usr/local/lib/streamhub/mediamtx --version
```

## 8. Configure Caddy's HTTPS virtual host

Add the following block to `/etc/caddy/Caddyfile`, substituting your real domain:

```caddy
stream.example.com {
    encode zstd gzip
    reverse_proxy 127.0.0.1:8095
}
```

Validate and reload Caddy:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

Allow Caddy to issue the certificate. Confirm HTTPS is reachable before continuing:

```bash
curl --silent --show-error --output /dev/null --write-out 'HTTPS response: %{http_code}\n' https://stream.example.com/
```

A `502` from the reverse proxy is expected at this stage because the web service is not enabled yet. The important check here is that TLS negotiation succeeds and Caddy presents a valid certificate for the requested hostname.

## 9. Create the StreamHub environment file

Copy the example, then replace the hostname:

```bash
sudo install -o root -g streamhub -m 0640 /opt/src/streamhub-sakura/config/streamhub.env.example /etc/streamhub/streamhub.env
sudoedit /etc/streamhub/streamhub.env
```

The file must contain exactly one active domain setting, for example:

```ini
STREAMHUB_DOMAIN=stream.example.com
```

This file is read by the privileged certificate synchronization helper. Keep it root-owned and do not place shell commands in it.

## 10. Provision initial credentials and persistent state

Run the state tool as the service account so the resulting file is already owned correctly:

```bash
sudo -u streamhub python3 /opt/src/streamhub-sakura/tools/provision_state.py tools/change_admin_password.py \
  --domain stream.example.com \
  --state-file /etc/streamhub/state.json
```

The tool prompts twice for a dashboard password of at least 16 characters, hashes it with PBKDF2-HMAC-SHA256, and creates a random ingest key. Save the ingest key in a password manager. This tool refuses to overwrite an existing state file; for upgrades, retain your current state and do not run provisioning again.

Confirm the state file does not contain plaintext dashboard credentials:

```bash
sudo stat -c '%U:%G %a %n' /etc/streamhub/state.json
sudo python3 -m json.tool /etc/streamhub/state.json >/dev/null
```

## 11. Install the Caddy certificate into the MediaMTX TLS directory

Install the certificate synchronization helper and make sure the Caddy certificate for your domain has been issued:

```bash
sudo install -o root -g root -m 0755 /opt/src/streamhub-sakura/deploy/bin/streamhub-caddy-sync /usr/local/sbin/streamhub-caddy-sync
sudo /usr/local/sbin/streamhub-caddy-sync
```

Confirm certificate and key permissions:

```bash
sudo openssl x509 -in /etc/streamhub/tls/server.crt -noout -subject -issuer -dates
sudo stat -c '%U:%G %a %n' /etc/streamhub/tls/server.crt /etc/streamhub/tls/server.key
```

The private key should be readable by the `streamhub` group but not world-readable. The helper rechecks the certificate SAN and expiry on every run.

## 12. Render and validate the initial MediaMTX configuration

Render the config using the provisioned stream key:

```bash
sudo -u streamhub python3 /opt/src/streamhub-sakura/tools/render_mediamtx.py \
  --state-file /etc/streamhub/state.json \
  --output /etc/streamhub/mediamtx.yml
sudo chown streamhub:streamhub /etc/streamhub/mediamtx.yml
sudo chmod 0640 /etc/streamhub/mediamtx.yml
sudo /usr/local/lib/streamhub/mediamtx --validate-conf=/etc/streamhub/mediamtx.yml
```

The MediaMTX API binds only to loopback. RTMP port `1935` and RTSP port `8554` are also local-only; RTMPS ingest listens on TCP `1936`.

## 13. Install the privileged configuration-commit helper

The web application writes a pending MediaMTX configuration and invokes one narrowly scoped root command to validate and replace it. Install that command root-owned:

```bash
sudo install -o root -g root -m 0755 /opt/src/streamhub-sakura/deploy/bin/streamhub-apply /usr/local/sbin/streamhub-apply
```

Install the restricted sudoers rule and validate it before starting the web application:

```bash
sudo install -o root -g root -m 0440 /opt/src/streamhub-sakura/deploy/sudoers.d/streamhub /etc/sudoers.d/streamhub
sudo visudo --check --file=/etc/sudoers.d/streamhub
sudo -u streamhub sudo -n -l
```

Do not broaden this rule to `/bin/bash`, Python, systemctl, or arbitrary command arguments. The application should only be allowed to call the fixed helper. The web unit intentionally omits `NoNewPrivileges=true` because that systemd setting would prevent the approved `sudo` privilege transition; the command scope is instead restricted by the root-owned sudoers rule.

## 14. Install and inspect systemd units

Copy the unit templates:

```bash
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/deploy/systemd/mediamtx.service /etc/systemd/system/mediamtx.service
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/deploy/systemd/streamhub-web.service /etc/systemd/system/streamhub-web.service
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/deploy/systemd/streamhub-supervisor.service /etc/systemd/system/streamhub-supervisor.service
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/deploy/systemd/streamhub-caddy-sync.service /etc/systemd/system/streamhub-caddy-sync.service
sudo install -o root -g root -m 0644 /opt/src/streamhub-sakura/deploy/systemd/streamhub-caddy-sync.timer /etc/systemd/system/streamhub-caddy-sync.timer
```

Compile the runtime code and check every referenced directory:

```bash
sudo python3 -m py_compile /opt/streamhub/app.py /opt/streamhub/supervisor.py
sudo test -x /usr/local/lib/streamhub/mediamtx
sudo test -r /etc/streamhub/state.json
sudo test -r /etc/streamhub/mediamtx.yml
sudo test -r /etc/streamhub/tls/server.crt
sudo test -r /etc/streamhub/tls/server.key
sudo test -r /opt/streamhub/assets/sakura-destination-01.webp
```

Reload systemd and inspect the resulting units:

```bash
sudo systemctl daemon-reload
sudo systemd-analyze verify \
  /etc/systemd/system/mediamtx.service \
  /etc/systemd/system/streamhub-web.service \
  /etc/systemd/system/streamhub-supervisor.service \
  /etc/systemd/system/streamhub-caddy-sync.service \
  /etc/systemd/system/streamhub-caddy-sync.timer
systemctl cat mediamtx streamhub-web streamhub-supervisor streamhub-caddy-sync.service
```

## 15. Start services in dependency order

Start MediaMTX first, then the web process and relay supervisor:

```bash
sudo systemctl enable --now mediamtx.service
sudo systemctl enable --now streamhub-web.service
sudo systemctl enable --now streamhub-supervisor.service
sudo systemctl enable --now streamhub-caddy-sync.timer
```

Run the initial sync once more, then check service state:

```bash
sudo /usr/local/sbin/streamhub-caddy-sync
systemctl --no-pager --full status mediamtx streamhub-web streamhub-supervisor
systemctl --no-pager status streamhub-caddy-sync.timer
```

## 16. Execute local and external smoke tests

The following local probes should succeed:

```bash
curl --fail http://127.0.0.1:8095/healthz
curl --fail http://127.0.0.1:9997/v3/info
ss -lntp
```

Verify that the dashboard web port is listening only on loopback and that the MediaMTX API is not reachable from an external interface. Confirm the exposed RTMPS port is listening on the intended public interface. Then browse to `https://stream.example.com/` and sign in with the password created in Step 10.

## 17. Test OBS ingest and one destination before adding the rest

In OBS, configure:

- **Server:** `rtmps://stream.example.com:1936/live`
- **Stream key:** the generated key shown in the StreamHub dashboard

Publish a short private test stream. Confirm the source status changes to LIVE. Add one destination using the platform's official ingest URL and stream key. Keep the route enabled, verify the target receives the stream, pause it, verify forwarding stops, then delete it and verify it disappears from state.

Do not populate all 15 destinations until single-target ingest and forwarding have passed. Bandwidth, codecs, provider policies, and ingest URL formats differ.

## 18. Confirm the final network exposure

Use a remote host or independent port scanner to confirm only intended ports are externally reachable. Review both the host firewall and any cloud security group. Keep `9997`, `8095`, `1935`, and `8554` private.

## Upgrade procedure

The editable Git checkout lives under `$HOME/src/streamhub-sakura`; `/opt/src/streamhub-sakura` is a read-only deployment snapshot and is not the working Git repository.

1. Schedule a maintenance window and notify anyone currently streaming.
2. Back up `/etc/streamhub/state.json`, `/etc/streamhub/mediamtx.yml`, `/etc/streamhub/tls/`, and the current `/opt/streamhub` tree to an encrypted location.
3. Fetch the reviewed release into the editable checkout:

   ```bash
   git -C "$HOME/src/streamhub-sakura" fetch --all --tags
   git -C "$HOME/src/streamhub-sakura" status --short
   git -C "$HOME/src/streamhub-sakura" checkout <reviewed-tag-or-commit>
   cd "$HOME/src/streamhub-sakura"
   make verify
   make shellcheck
   ```

4. Replace the read-only deployment snapshot atomically from the reviewed Git commit:

   ```bash
   sudo install -d -o root -g root -m 0755 /opt/src/streamhub-sakura.next
   git -C "$HOME/src/streamhub-sakura" archive HEAD | sudo tar -x -C /opt/src/streamhub-sakura.next
   sudo chown -R root:root /opt/src/streamhub-sakura.next
   sudo mv /opt/src/streamhub-sakura /opt/src/streamhub-sakura.previous
   sudo mv /opt/src/streamhub-sakura.next /opt/src/streamhub-sakura
   ```

5. Copy only `src/app.py`, `src/supervisor.py`, and the reviewed `assets/` from `/opt/src/streamhub-sakura` to `/opt/streamhub`. Do not replace `/etc/streamhub/state.json`, `/etc/streamhub/mediamtx.yml`, or TLS files during a routine UI/backend update.
6. Compile the updated runtime code, restart `streamhub-web` and `streamhub-supervisor`, and rerun the smoke tests. Restart MediaMTX only if its binary or configuration has also changed.
7. If health checks fail, restore `/opt/streamhub` from the previous copy and restart the affected services. Preserve persistent state unless a documented migration explicitly requires a backup-and-convert operation.

No `.sh` installer is provided. Deployment, upgrades, and rollback are intentionally explicit administrator operations.
