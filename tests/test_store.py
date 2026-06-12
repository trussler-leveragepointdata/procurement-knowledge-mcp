"""Tests for procurement.store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import ingest
from procurement.store import (
    KnowledgeStore,
    load_documents_jsonl,
    missing_artifacts,
    truncate_document_text,
)


def _write_minimal_artifacts(processed: Path, index: Path) -> None:
    processed.mkdir(parents=True)
    index.mkdir(parents=True)
    record = {
        "doc_id": "invoices__invoice_1",
        "source_path": "invoices/invoice_1.pdf",
        "doc_type": "invoice",
        "order_id": "1",
        "period": None,
        "full_text": "Invoice body",
        "pages": [{"page": 1, "text": "Invoice body"}],
        "confidence": 0.8,
        "field_provenance": {"order_id": "body"},
        "extraction_method": "pymupdf",
    }
    (processed / "documents.jsonl").write_text(
        json.dumps(record) + "\n",
        encoding="utf-8",
    )
    (processed / "order_index.json").write_text(
        json.dumps({"1": ["invoices__invoice_1"]}),
        encoding="utf-8",
    )
    (processed / "catalog.json").write_text(
        json.dumps(
            {
                "ingest_metadata": {"document_count": 1, "generated_at": "2026-01-01T00:00:00Z"},
                "document_counts": {"invoice": 1},
                "invoices_missing_po": ["1"],
                "pos_missing_invoice": [],
                "orders_with_complete_set": [],
                "scanned_invoices_excluded_from_order_index": ["invoices__batch1_1486"],
                "inventory_reports": [],
                "duplicate_basenames": {},
            },
        ),
        encoding="utf-8",
    )
    (processed / "order_comparisons.json").write_text(
        json.dumps(
            {
                "1": {
                    "order_id": "1",
                    "overall_status": "missing_purchase_order",
                    "documents_present": ["invoice"],
                },
            },
        ),
        encoding="utf-8",
    )
    (index / "knowledge.db").write_bytes(b"SQLite format 3\x00")


def test_missing_artifacts_reports_all_paths(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    processed.mkdir()
    index.mkdir()
    missing = missing_artifacts(processed_dir=processed, index_dir=index)
    assert any("documents.jsonl" in path for path in missing)
    assert any("knowledge.db" in path for path in missing)


def test_load_documents_jsonl_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "documents.jsonl"
    path.write_text(
        '\n{"doc_id": "a", "source_path": "x", "doc_type": "invoice"}\n\n',
        encoding="utf-8",
    )
    documents = load_documents_jsonl(path)
    assert documents["a"]["doc_id"] == "a"


def test_knowledge_store_load_raises_when_artifacts_missing(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    processed.mkdir()
    index.mkdir()
    with pytest.raises(FileNotFoundError, match="Processed artifacts missing"):
        KnowledgeStore.load(processed_dir=processed, index_dir=index)


def test_knowledge_store_load_and_query(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    _write_minimal_artifacts(processed, index)
    store = KnowledgeStore.load(processed_dir=processed, index_dir=index)

    assert store.get_document("invoices__invoice_1") is not None
    assert store.list_documents(order_id="1")[0]["doc_id"] == "invoices__invoice_1"
    assert store.list_documents(order_id="999") == []
    assert store.get_gaps("invoices_missing_po") == ["1"]
    assert store.get_gaps("scanned_invoices_excluded_from_order_index") == [
        "invoices__batch1_1486",
    ]
    assert store.list_documents(doc_type="invoice")[0]["doc_type"] == "invoice"
    assert store.list_documents(period="2018-01") == []
    assert store.get_comparison("1")["overall_status"] == "missing_purchase_order"
    summary = store.summary()
    assert summary["document_count"] == 1
    assert summary["invoices_missing_po_count"] == 1


def test_get_gaps_unknown_type_raises(tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    _write_minimal_artifacts(processed, index)
    store = KnowledgeStore.load(processed_dir=processed, index_dir=index)
    with pytest.raises(ValueError, match="Unknown gap_type"):
        store.get_gaps("unknown_gap")


def test_truncate_document_text() -> None:
    record = {
        "full_text": "a" * 3000,
        "pages": [{"page": 1, "text": "b" * 3000}],
    }
    truncated = truncate_document_text(record, max_chars=100)
    assert truncated["text_truncated"] is True
    assert truncated["full_text"].endswith("...")
    assert len(truncated["pages"][0]["text"]) > 100

    short = truncate_document_text({"full_text": "short", "pages": []}, max_chars=100)
    assert short["text_truncated"] is False


@pytest.mark.integration
def test_store_on_ingested_corpus(data_dir: Path, tmp_path: Path) -> None:
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    ingest.run_ingest(data_dir=data_dir, processed_dir=processed, index_dir=index)
    store = KnowledgeStore.load(processed_dir=processed, index_dir=index)

    docs = store.list_documents(order_id="10687")
    assert {doc["doc_type"] for doc in docs} >= {"invoice", "shipping_order"}
    assert "10436" in store.get_gaps("invoices_missing_po")
    hits = store.search_documents("supply goods", doc_type="contract", limit=3)
    assert hits
