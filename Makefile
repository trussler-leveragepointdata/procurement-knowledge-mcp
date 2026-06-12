.PHONY: default check sync lint typecheck test test-cov format ingest mcp

# Load optional .env (e.g. UV_PROJECT_ENVIRONMENT for external-volume setups)
-include .env
export

default: check

sync:
	uv sync --all-groups

check: lint typecheck test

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

ingest: check
	uv run python ingest.py

mcp: check
	uv run python mcp_server.py
