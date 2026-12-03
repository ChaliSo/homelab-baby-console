.PHONY: install lint typecheck test migrate run-bridge run-agent

install:
	uv sync --all-groups

lint:
	uv run ruff format --check .
	uv run ruff check .

typecheck:
	uv run mypy

test:
	uv run pytest

migrate:
	uv run alembic upgrade head

run-bridge: migrate
	uv run uvicorn weixin_ha_bridge.main:app --app-dir apps/weixin_ha_bridge/src --host 0.0.0.0 --port 8080

run-agent:
	uv run uvicorn agent_runner.main:app --app-dir apps/agent_runner/src --host 0.0.0.0 --port 8081
