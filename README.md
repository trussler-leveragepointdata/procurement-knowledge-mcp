# Procurement Knowledge MCP

Local data pipeline and MCP server for querying a procurement and inventory document corpus (invoices, purchase orders, shipping orders, inventory reports, contracts).

**Status:** Scaffold complete (steps 1-1b). Pipeline ingestion and MCP tools are implemented incrementally in later steps.

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) package manager
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) (required once extraction is implemented; `brew install tesseract` on macOS)
- [Cursor](https://cursor.com/) or another MCP-compatible client (for agent integration)

## Setup

### 1. Install uv

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. Open the project

```bash
cd /path/to/procurement-knowledge-mcp
```

### 3. Configure virtual environment (external drives)

If the project lives on an external volume, `uv` may fail to create `.venv` on that drive due to macOS `._*` (AppleDouble) files breaking wheel installs.

Copy the example env file and point the venv to local disk:

```bash
cp .env.example .env
```

Edit `.env`:

```bash
UV_PROJECT_ENVIRONMENT=/Users/you/.venvs/procurement-knowledge-mcp
```

Create the directory if needed:

```bash
mkdir -p ~/.venvs
```

### 4. Install dependencies

```bash
make sync
```

Or:

```bash
uv sync --all-groups
```

Use `make` or `source .env` before bare `uv run` commands so the correct venv is used.

## Development workflow

Quality gates run before ingest and MCP:

```bash
make          # same as make check
make check    # ruff lint + format check + mypy + pytest
make test     # pytest with terminal coverage
make test-cov # pytest with terminal + HTML coverage (htmlcov/)
make lint     # ruff only
make format   # auto-format with ruff
```

| Target          | Description                                              |
|-----------------|----------------------------------------------------------|
| `make sync`     | Install dependencies (`uv sync --all-groups`)            |
| `make check`    | Lint, typecheck, and test (includes coverage summary)    |
| `make test`     | pytest with terminal coverage (`term-missing`)           |
| `make test-cov` | pytest with terminal + HTML coverage report (`htmlcov/`) |
| `make ingest`   | Run check, then ingest pipeline                          |
| `make mcp`      | Run check, then MCP server (stdio)                       |

Coverage artifacts (`.coverage`, `htmlcov/`) are gitignored.

**Note:** `make ingest` currently only creates `processed/` and `index/` and prints a scaffold message. Full ingestion is added in steps 2-6.

## Run the ingest pipeline

```bash
make ingest
```

Optional paths:

```bash
uv run python ingest.py --data ./data --processed ./processed --index ./index
```

Ensure `.env` is loaded or use `make ingest`.

## Run the MCP server

For local terminal testing (runs quality gates first):

```bash
make mcp
```

The server uses **stdio** transport and will block waiting for a client. Press Ctrl+C to stop.

For Cursor and other agents, configure MCP to spawn the server directly (see below). Agents should not rely on `make mcp` from the IDE.

### MCP artifact guard

Tools require processed artifacts:

- `processed/documents.jsonl`
- `index/knowledge.db`

These are produced after pipeline steps 2-6. Until then, the server may start, but tools that call `_check_artifacts()` will fail with a clear error.

## Connect Cursor to this MCP server

Create `.cursor/mcp.json` in the project root (paths are machine-specific):

```json
{
  "mcpServers": {
    "procurement-knowledge": {
      "command": "/Users/you/.venvs/procurement-knowledge-mcp/bin/python",
      "args": [
        "/absolute/path/to/procurement-knowledge-mcp/mcp_server.py"
      ],
      "cwd": "/absolute/path/to/procurement-knowledge-mcp"
    }
  }
}
```

Replace `command` with the Python from your `UV_PROJECT_ENVIRONMENT` in `.env`, and use absolute paths for `args` and `cwd`.

Reload MCP in Cursor (Settings ? MCP). Use Agent mode and ask the agent to use **procurement-knowledge** tools.

## Project layout

```
procurement-knowledge-mcp/
  data/                 # Source documents (read-only)
  processed/            # Generated JSONL artifacts (gitignored)
  index/                # SQLite FTS index (gitignored)
  procurement/          # Pipeline library modules
  ingest.py             # Ingest CLI entry point
  mcp_server.py         # MCP server (stdio)
  tests/                # pytest suite
  pyproject.toml        # Dependencies and tool config
  uv.lock               # Locked dependencies
  Makefile              # check, ingest, mcp targets
```

## Pipeline stages (planned)

```
discover -> extract -> model -> compare -> chunk -> index
```

| Step | Module                 | Output (planned)                            |
|------|------------------------|---------------------------------------------|
| 2    | `discover.py`          | File registry, `doc_id`, duplicate handling |
| 3    | `extract.py`           | PDF text + OCR                              |
| 4    | `model.py`             | `documents.jsonl`, `order_index.json`       |
| 5    | `compare.py`           | `catalog.json`, `order_comparisons.json`      |
| 6    | `chunk.py`, `index.py` | `chunks.jsonl`, `knowledge.db`              |
| 8    | `mcp_server.py`        | Full MCP tool suite                         |

## Testing

```bash
make test
```

Expected at scaffold stage: **5 passed, 1 skipped** (`test_discover` until step 2).

Verbose output:

```bash
set -a && source .env && set +a && uv run pytest -v
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| `uv run` fails with `._ruff` / RECORD error on external drive | Use `.env` with `UV_PROJECT_ENVIRONMENT` on local disk; prefer `make` targets |
| `Processed artifacts missing` | Complete ingest pipeline (steps 2-6) |
| `make mcp` hangs | Normal ù stdio server waiting for client; Ctrl+C to exit |
| Bare `uv run` creates `.venv` on external drive | Always `make` or `source .env` first |

## AI-assisted development

This project was developed with AI assistance (Cursor). Design decisions are captured in the capability tracker during development; validation is via `make check` and assignment-style MCP queries once the pipeline is complete.
