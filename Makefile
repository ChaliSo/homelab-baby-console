SHELL := /bin/bash

# Keep Node.js project-scoped on macOS: Homebrew installs node@24 keg-only, so
# prefer it for repository commands without replacing the globally linked Node.
NODE24_HOMEBREW_BIN := $(firstword $(wildcard /opt/homebrew/opt/node@24/bin /usr/local/opt/node@24/bin))
ifneq ($(NODE24_HOMEBREW_BIN),)
export PATH := $(NODE24_HOMEBREW_BIN):$(PATH)
endif

.PHONY: check verify test test-babybuddy test-bridge test-frontend test-scripts \
	images source-archive sbom release-artifacts clean-dist \
	hbl02-up hbl02-smoke hbl02-stop hbl02-clean

# The single required local/CI quality gate.
check: verify test

verify:
	./scripts/verify-baseline.sh

test: test-babybuddy test-bridge test-frontend test-scripts

test-babybuddy:
	cd babybuddy-custom && \
		test -x .venv-import/bin/python && \
		DJANGO_SETTINGS_MODULE=babybuddy.settings.test \
		.venv-import/bin/python manage.py test --exclude-tag isolate --verbosity 1 && \
		DJANGO_SETTINGS_MODULE=babybuddy.settings.test \
		.venv-import/bin/python manage.py test --tag isolate --verbosity 1

test-bridge:
	cd wechat-ha-baby-bridge && \
		test -x .venv/bin/python && \
		.venv/bin/pytest -q && \
		.venv/bin/ruff format --check . && \
		.venv/bin/ruff check . && \
		.venv/bin/mypy apps packages

test-frontend:
	@node_major="$$(node -p 'process.versions.node.split(".")[0]')" && \
		if [[ "$${node_major}" != "24" ]]; then \
			echo "frontend gate requires Node.js 24; found $$(node --version)" >&2; \
			exit 1; \
		fi
	cd babybuddy-custom && \
		test -x node_modules/.bin/prettier && \
		test -x node_modules/.bin/stylelint && \
		test -x node_modules/.bin/gulp && \
		node_modules/.bin/prettier package.json gulpfile.js gulpfile.config.js \
			"*/static_src/js/**/*.js" "tests/**/*.cjs" --check && \
		node --check control_tower/static_src/js/dashboard.js && \
		node --check control_tower/static_src/js/sleep-focus-edit.js && \
		node --test tests/frontend-smoke.test.cjs && \
		node_modules/.bin/stylelint "*/static_src/scss/**/*.scss" && \
		node_modules/.bin/gulp build

test-scripts:
	bash -n scripts/hbl07-recovery scripts/repro-build.sh scripts/source-archive.sh \
		scripts/verify-baseline.sh wechat-ha-baby-bridge/scripts/hbl02
	sh -n wechat-ha-baby-bridge/scripts/uat.sh \
		wechat-ha-baby-bridge/deploy/docker/backup-sqlite.sh
	python3 -c 'compile(open("scripts/generate-sbom.py", encoding="utf-8").read(), "scripts/generate-sbom.py", "exec")'

images:
	./scripts/repro-build.sh

source-archive:
	./scripts/source-archive.sh

sbom:
	./scripts/generate-sbom.py

release-artifacts: images source-archive sbom

clean-dist:
	@test -d dist && find dist -mindepth 1 -maxdepth 1 -type f -delete || true

hbl02-up:
	./wechat-ha-baby-bridge/scripts/hbl02 up

hbl02-smoke:
	./wechat-ha-baby-bridge/scripts/hbl02 smoke

hbl02-stop:
	./wechat-ha-baby-bridge/scripts/hbl02 stop

hbl02-clean:
	./wechat-ha-baby-bridge/scripts/hbl02 clean
