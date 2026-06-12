"""Tests for mcp_server.py."""

from __future__ import annotations

import asyncio
import builtins
import json
from pathlib import Path

import pytest

import mcp_server


def test_create_server_import_error(monkeypatch: pytest.MonkeyPatch) -> None:
    real_import = builtins.__import__

    def fake_import(name: str, *args, **kwargs):
        if name == "mcp.server.fastmcp":
            raise ImportError("missing mcp")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(ImportError, match="Install dependencies"):
        mcp_server.create_server()


def test_get_knowledge_base_summary_with_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("mcp")
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    processed.mkdir()
    index.mkdir()
    (processed / "documents.jsonl").write_text("", encoding="utf-8")
    (processed / "order_index.json").write_text("{}", encoding="utf-8")
    (processed / "catalog.json").write_text("{}", encoding="utf-8")
    (processed / "order_comparisons.json").write_text("{}", encoding="utf-8")
    (index / "knowledge.db").write_bytes(b"")

    monkeypatch.setattr(mcp_server, "PROCESSED_DIR", processed)
    monkeypatch.setattr(mcp_server, "INDEX_DIR", index)

    server = mcp_server.create_server()
    result = asyncio.run(server.call_tool("get_knowledge_base_summary", {}))
    payload = json.loads(result[0].text)
    assert payload["status"] == "scaffold"


def test_mcp_main_success(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeMcp:
        def run(self, transport: str) -> None:
            assert transport == "stdio"

    monkeypatch.setattr(mcp_server, "create_server", lambda: FakeMcp())
    assert mcp_server.main() == 0


def test_mcp_main_file_not_found(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def raise_missing() -> None:
        raise FileNotFoundError("artifacts missing")

    monkeypatch.setattr(mcp_server, "create_server", raise_missing)
    assert mcp_server.main() == 1
    assert "Error:" in capsys.readouterr().err


def test_mcp_main_import_error(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def raise_import() -> None:
        raise ImportError("no mcp")

    monkeypatch.setattr(mcp_server, "create_server", raise_import)
    assert mcp_server.main() == 1
    assert "Error:" in capsys.readouterr().err


def test_mcp_main_entry_point() -> None:
    module_path = Path(mcp_server.__file__)
    source = module_path.read_text(encoding="utf-8").replace(
        '        mcp.run(transport="stdio")',
        "        return 0",
    )
    globs: dict[str, object] = {
        "__name__": "__main__",
        "__file__": str(module_path),
        "__builtins__": __builtins__,
    }
    with pytest.raises(SystemExit) as exc_info:
        exec(compile(source, str(module_path), "exec"), globs)
    assert exc_info.value.code == 0
