# Changelog

## Sakura Afterhours · destination cutouts

- Extracted app and relay supervisor into individually reviewable Python source files.
- Packaged 25 individual destination portraits separately from seven header-only portraits.
- Included destination portrait assignment controls and uniqueness checks.
- Included destination deletion UI/API and relay cleanup behavior.
- Included manual Debian deployment components for MediaMTX, Caddy, systemd, and restricted sudo.
- Marked dashboard session cookies Secure, HttpOnly, and SameSite=Strict for the HTTPS deployment model.
