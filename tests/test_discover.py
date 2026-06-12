"""Tests for procurement.discover."""

from __future__ import annotations

from pathlib import Path

import pytest

from procurement.discover import (
    discover_files,
    infer_doc_type,
    is_discoverable_file,
    make_doc_id,
)


def test_discover_files_finds_corpus_documents(data_dir: Path) -> None:
    result = discover_files(data_dir)
    assert len(result.entries) == 45
    doc_ids = [entry.doc_id for entry in result.entries]
    assert len(doc_ids) == len(set(doc_ids))
    assert result.duplicate_paths_skipped == []


def test_is_discoverable_file_rejects_hidden_dotfiles() -> None:
    assert is_discoverable_file(Path("._invoice.pdf"), "invoices/._invoice.pdf") is False
    assert is_discoverable_file(Path(".DS_Store"), "invoices/.DS_Store") is False
    assert is_discoverable_file(Path("invoice_10687.pdf"), "invoices/invoice_10687.pdf") is True


def test_make_doc_id_uses_full_path() -> None:
    invoice_id = make_doc_id("invoices/invoice_10687.pdf")
    shipping_id = make_doc_id("shipping_orders/order_10687.pdf")
    assert invoice_id != shipping_id
    assert invoice_id == "invoices__invoice_10687"
    assert shipping_id == "shipping_orders__order_10687"


def test_doc_type_from_parent_folder(data_dir: Path) -> None:
    result = discover_files(data_dir)
    by_type = result.by_doc_type
    assert by_type["invoice"] == 13
    assert by_type["purchase_order"] == 8
    assert by_type["shipping_order"] == 16
    assert by_type["inventory_report"] == 7
    assert by_type["contract"] == 1


def test_doc_id_collision_disambiguated(tmp_path: Path) -> None:
    data = tmp_path / "data"
    invoices = data / "invoices"
    invoices.mkdir(parents=True)
    (invoices / "a-b.pdf").write_bytes(b"1")
    (invoices / "a_b.pdf").write_bytes(b"2")

    result = discover_files(data)
    doc_ids = [entry.doc_id for entry in result.entries]
    assert len(doc_ids) == 2
    assert len(set(doc_ids)) == 2
    warnings = [w for entry in result.entries for w in entry.ingest_warnings]
    assert any("doc_id_disambiguated" in w for w in warnings)


def test_duplicate_basename_flagged(tmp_path: Path) -> None:
    data = tmp_path / "data"
    (data / "invoices").mkdir(parents=True)
    (data / "purchase_orders").mkdir(parents=True)
    (data / "invoices" / "report.pdf").write_bytes(b"1")
    (data / "purchase_orders" / "report.pdf").write_bytes(b"2")

    result = discover_files(data)
    assert "report.pdf" in result.basename_index
    colliding = [e for e in result.entries if e.basename == "report.pdf"]
    assert all(entry.basename_collision for entry in colliding)


def test_infer_doc_type_unknown_folder() -> None:
    with pytest.raises(ValueError, match="Unknown document folder"):
        infer_doc_type("unknown_folder/doc.pdf")


def test_discover_files_missing_data_dir(tmp_path: Path) -> None:
    missing = tmp_path / "missing"
    with pytest.raises(FileNotFoundError, match="Data directory not found"):
        discover_files(missing)


def test_discover_skips_duplicate_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = tmp_path / "data"
    invoices = data / "invoices"
    invoices.mkdir(parents=True)
    dup_pdf = invoices / "dup.pdf"
    dup_pdf.write_bytes(b"1")

    real_rglob = Path.rglob

    def rglob_with_duplicate(self: Path, pattern: str):
        if self.resolve() == data.resolve() and pattern == "*":
            return iter([dup_pdf, dup_pdf])
        return real_rglob(self, pattern)

    monkeypatch.setattr(Path, "rglob", rglob_with_duplicate)

    result = discover_files(data)
    assert result.duplicate_paths_skipped == ["invoices/dup.pdf"]
    assert len(result.entries) == 1


def test_skips_hidden_dotfiles_in_tree(tmp_path: Path) -> None:
    data = tmp_path / "data"
    invoices = data / "invoices"
    invoices.mkdir(parents=True)
    (invoices / "invoice_1.pdf").write_bytes(b"ok")
    (invoices / "._invoice_1.pdf").write_bytes(b"junk")
    (invoices / ".DS_Store").write_bytes(b"junk")

    result = discover_files(data)
    assert len(result.entries) == 1
    assert result.entries[0].basename == "invoice_1.pdf"
