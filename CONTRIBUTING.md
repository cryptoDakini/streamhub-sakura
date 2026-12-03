# Contributing

1. Fork or branch from the current default branch.
2. Keep changes focused and document any service, port, state-format, or migration impact.
3. Never commit `state.json`, session secrets, TLS keys, credentials, or real provider ingest keys.
4. Run the Python syntax checks, unit tests, and `tools/verify_repo.py` before opening a pull request.
5. For UI changes, verify desktop and narrow mobile layouts and check that all character artwork remains fully visible with `object-fit: contain`.
6. For destination changes, test add, edit, pause, enable, delete, duplicate portrait rejection, and relay process cleanup.
7. For deployment changes, review Unix ownership, sudo scope, systemd sandboxing, and port exposure.

Do not add one-command installation behavior without an explicit maintainer decision.
