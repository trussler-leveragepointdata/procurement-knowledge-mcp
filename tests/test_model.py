"""Tests for procurement.model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from procurement.discover import discover_files
from procurement.extract import extract_document
from procurement.model import (
    ORDER_INDEX_METADATA_KEY,
    build_document_record,
    build_order_index,
    write_model_artifacts,
)


def test_build_document_record_round_trip(data_dir: Path) -> None:
    discovery = discover_files(data_dir)
    entry = next(e for e in discovery.entries if e.basename == "invoice_10687.pdf")
    extract = extract_document(entry.absolute_path)
    record = build_document_record(entry, extract)
    assert record["doc_id"] == entry.doc_id
    assert record["order_id"] == "10687"
    assert record["confidence"] in {"high", "medium", "low"}
    assert record["full_text"] == extract.full_text
    assert record["basename_collision"] == entry.basename_collision


@pytest.mark.integration
def test_build_order_index_links_order_10687(data_dir: Path) -> None:
    discovery = discover_files(data_dir)
    records = []
    for entry in discovery.entries:
        extract = extract_document(entry.absolute_path)
        records.append(build_document_record(entry, extract))

    order_index = build_order_index(records)
    assert "10687" in order_index
    doc_ids = order_index["10687"]
    assert any("invoice_10687" in doc_id for doc_id in doc_ids)
    assert any("order_10687" in doc_id for doc_id in doc_ids)
    assert ORDER_INDEX_METADATA_KEY in order_index


@pytest.mark.integration
def test_write_model_artifacts(tmp_path: Path, data_dir: Path) -> None:
    discovery = discover_files(data_dir)
    records = []
    for entry in discovery.entries:
        records.append(build_document_record(entry, extract_document(entry.absolute_path)))
    order_index = build_order_index(records)
    processed = tmp_path / "processed"
    write_model_artifacts(records=records, order_index=order_index, processed_dir=processed)

    lines = (processed / "documents.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 45
    first = json.loads(lines[0])
    assert "doc_id" in first
    assert "field_provenance" in first

    loaded_index = json.loads((processed / "order_index.json").read_text(encoding="utf-8"))
    assert isinstance(loaded_index, dict)


def test_build_order_index_tracks_excluded_scanned_invoices() -> None:
    records = [
        {
            "doc_id": "invoices__batch1",
            "doc_type": "invoice",
            "extraction_method": "ocr",
            "order_id": None,
            "field_provenance": {},
        },
        {
            "doc_id": "invoices__invoice_1",
            "doc_type": "invoice",
            "extraction_method": "pymupdf",
            "order_id": "1",
            "field_provenance": {"order_id": "body"},
        },
    ]
    order_index = build_order_index(records)
    assert order_index["1"] == ["invoices__invoice_1"]
    excluded = order_index[ORDER_INDEX_METADATA_KEY]["scanned_invoices_excluded_from_order_index"]
    assert "invoices__batch1" in excluded

    fallback_records = records + [
        {
            "doc_id": "invoices__batch2",
            "doc_type": "invoice",
            "extraction_method": "ocr",
            "order_id": "999",
            "field_provenance": {"order_id": "filename_fallback"},
        },
    ]
    fallback_index = build_order_index(fallback_records)
    excluded_fallback = fallback_index[ORDER_INDEX_METADATA_KEY][
        "scanned_invoices_excluded_from_order_index"
    ]
    assert "invoices__batch2" in excluded_fallback
    assert "999" not in fallback_index


@pytest.mark.integration
def test_full_corpus_model_integration(data_dir: Path) -> None:
    discovery = discover_files(data_dir)
    records = [
        build_document_record(entry, extract_document(entry.absolute_path))
        for entry in discovery.entries
    ]
    assert len(records) == 45
    order_index = build_order_index(records)
    order_keys = [key for key in order_index if not key.startswith("_")]
    assert len(order_keys) >= 8
