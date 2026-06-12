"""Tests for ingest.py."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import ingest


def test_run_ingest_missing_data_dir(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    with pytest.raises(FileNotFoundError, match="Data directory not found"):
        ingest.run_ingest(data_dir=missing)


def test_run_ingest_logs_duplicate_path_and_basename_summary(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = tmp_path / "data"
    invoices = data / "invoices"
    purchase_orders = data / "purchase_orders"
    invoices.mkdir(parents=True)
    purchase_orders.mkdir(parents=True)
    dup_pdf = invoices / "report.pdf"
    dup_pdf.write_bytes(b"1")
    (purchase_orders / "report.pdf").write_bytes(b"2")

    real_rglob = Path.rglob

    def rglob_with_duplicate(self: Path, pattern: str):
        if self.resolve() == data.resolve() and pattern == "*":
            return iter([dup_pdf, dup_pdf, purchase_orders / "report.pdf"])
        return real_rglob(self, pattern)

    monkeypatch.setattr(Path, "rglob", rglob_with_duplicate)

    processed = tmp_path / "processed"
    index = tmp_path / "index"
    ingest.run_ingest(data_dir=data, processed_dir=processed, index_dir=index)

    out = capsys.readouterr().out
    assert "duplicate paths skipped: 1" in out
    assert "duplicate basenames: 1" in out


def test_main_missing_data_returns_one(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    missing = tmp_path / "missing"
    rc = ingest.main(["--data", str(missing)])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err


@pytest.mark.integration
def test_ingest_main_entry_point(
    data_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "ingest.py",
            "--data",
            str(data_dir),
            "--processed",
            str(processed),
            "--index",
            str(index),
        ],
    )
    module_path = Path(ingest.__file__)
    source = module_path.read_text(encoding="utf-8")
    globs: dict[str, object] = {
        "__name__": "__main__",
        "__file__": str(module_path),
        "__builtins__": __builtins__,
    }
    with pytest.raises(SystemExit) as exc_info:
        exec(compile(source, str(module_path), "exec"), globs)
    assert exc_info.value.code == 0
