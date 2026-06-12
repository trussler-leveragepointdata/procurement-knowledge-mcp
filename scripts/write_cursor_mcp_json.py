#!/usr/bin/env python3
"""Write .cursor/mcp.json for the procurement-knowledge MCP server."""

from __future__ import annotations

import json
from pathlib import Path

MCP_JSON = {
    "mcpServers": {
        "procurement-knowledge": {
            "command": "${workspaceFolder}/scripts/run_mcp.sh",
        }
    }
}


def write_cursor_mcp_json(project_root: Path | None = None) -> Path:
    root = project_root or Path(__file__).resolve().parent.parent
    cursor_dir = root / ".cursor"
    cursor_dir.mkdir(parents=True, exist_ok=True)
    path = cursor_dir / "mcp.json"
    path.write_text(json.dumps(MCP_JSON, indent=2) + "\n", encoding="utf-8")
    return path


def main() -> int:
    path = write_cursor_mcp_json()
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
