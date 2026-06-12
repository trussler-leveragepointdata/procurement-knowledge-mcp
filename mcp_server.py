#!/usr/bin/env python3
"""Procurement knowledge base MCP server (stdio transport)."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
PROCESSED_DIR = PROJECT_ROOT / "processed"
INDEX_DIR = PROJECT_ROOT / "index"


def _check_artifacts() -> None:
    """Fail fast if ingest has not been run."""
    required = [
        PROCESSED_DIR / "documents.jsonl",
        INDEX_DIR / "knowledge.db",
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Processed artifacts missing. Run `make ingest` or `uv run python ingest.py` first.\n"
            + "\n".join(f"  - {p}" for p in missing)
        )


def create_server():
    """Create and configure the FastMCP server (tools wired in step 8)."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise ImportError("Install dependencies: uv sync --all-groups") from exc

    mcp = FastMCP(
        "procurement-knowledge",
        instructions=(
            "Procurement and inventory knowledge base. Use tool results and sources[] "
            "for grounded answers. Cite source_path and page; disclose low-confidence fields."
        ),
    )

    # TODO: step 8 - register tools:
    # search_documents, list_documents, get_document,
    # find_document_gaps, compare_order_documents, get_knowledge_base_summary

    @mcp.tool()
    def get_knowledge_base_summary() -> dict:
        """Placeholder until full pipeline and store are implemented."""
        _check_artifacts()
        return {
            "status": "scaffold",
            "message": "MCP server scaffold ready; tools coming in step 8.",
        }

    return mcp


def main() -> int:
    try:
        mcp = create_server()
        mcp.run(transport="stdio")
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
