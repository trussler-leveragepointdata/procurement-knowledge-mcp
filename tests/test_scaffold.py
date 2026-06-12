"""Smoke tests for project scaffold (step 1 / 1b)."""

from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path

import pytest

import ingest
import mcp_server
import procurement


def test_procurement_package_imports() -> None:
    assert procurement.__version__ == "0.1.0"
    for module_name in (
        "discover",
        "extract",
        "parse",
        "model",
        "compare",
        "chunk",
        "index",
        "citations",
        "store",
    ):
        importlib.import_module(f"procurement.{module_name}")


def test_data_directory_exists(data_dir) -> None:
    assert data_dir.is_dir(), f"Expected corpus at {data_dir}"


def test_ingest_main_returns_zero(data_dir, tmp_path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    rc = ingest.main(
        ["--data", str(data_dir), "--processed", str(processed), "--index", str(index)],
    )
    assert rc == 0
    assert processed.is_dir()
    assert index.is_dir()


def test_mcp_check_artifacts_raises_when_missing(
    tmp_path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    processed.mkdir()
    index.mkdir()
    monkeypatch.setattr(mcp_server, "PROCESSED_DIR", processed)
    monkeypatch.setattr(mcp_server, "INDEX_DIR", index)
    with pytest.raises(FileNotFoundError, match="Processed artifacts missing"):
        mcp_server._check_artifacts()


def test_mcp_create_server_without_running() -> None:
    pytest.importorskip("mcp")
    server = mcp_server.create_server()
    assert server is not None


def test_write_cursor_mcp_json(tmp_path) -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "write_cursor_mcp_json.py"
    spec = importlib.util.spec_from_file_location("write_cursor_mcp_json", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    path = module.write_cursor_mcp_json(tmp_path)
    assert path == tmp_path / ".cursor" / "mcp.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    server = payload["mcpServers"]["procurement-knowledge"]
    assert server["command"] == "${workspaceFolder}/scripts/run_mcp.sh"
