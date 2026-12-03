.PHONY: compile test verify shellcheck

compile:
	python3 -m py_compile src/app.py src/supervisor.py tools/provision_state.py tools/change_admin_password.py tools/render_mediamtx.py tools/verify_repo.py

test: compile
	python3 -m unittest discover -s tests -v

verify: test
	python3 tools/verify_repo.py

shellcheck:
	bash -n deploy/bin/streamhub-apply deploy/bin/streamhub-caddy-sync
