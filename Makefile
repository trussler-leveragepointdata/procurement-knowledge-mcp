.PHONY: default check sync lint typecheck test test-fast test-integration test-cov format cursor-setup smoke ingest mcp

# Load optional .env (e.g. UV_PROJECT_ENVIRONMENT for external-volume setups)
-include .env
export

default: check

sync:
	uv sync --all-groups

check: lint typecheck test

test-fast:
	uv run pytest -q -m "not integration"

test-integration:
	uv run pytest -q -m integration

lint:
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest -q --cov --cov-report=term-missing

test-cov:
	uv run pytest -q --cov --cov-report=term-missing --cov-report=html

format:
	uv run ruff format .

cursor-setup: sync
	@chmod +x scripts/run_mcp.sh
	@echo "Cursor MCP: .cursor/mcp.json (server: procurement-knowledge)"
	@echo "Next: make ingest, then reload Cursor (Developer: Reload Window) and enable MCP in Settings."

smoke:
	uv run python scripts/smoke_test_mcp.py

ingest: test-fast
	uv run python ingest.py

mcp: test-fast
	uv run python mcp_server.py
