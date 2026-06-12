"""Tests for procurement.chunk."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from procurement.chunk import (
    build_chunks,
    chunk_document,
    clean_contract_page_text,
    document_text,
    write_chunk_artifacts,
)
from procurement.discover import discover_files
from procurement.extract import extract_document
from procurement.model import build_document_record


def test_invoice_chunks_one_per_page() -> None:
    record = {
        "doc_id": "invoices__invoice_1",
        "source_path": "invoices/invoice_1.pdf",
        "doc_type": "invoice",
        "order_id": "1",
        "period": None,
        "pages": [
            {"page": 1, "text": "Invoice page one"},
            {"page": 2, "text": "Invoice page two"},
        ],
        "full_text": "ignored",
    }
    chunks = chunk_document(record)
    assert [chunk["chunk_id"] for chunk in chunks] == [
        "invoices__invoice_1__p1",
        "invoices__invoice_1__p2",
    ]
    assert chunks[0]["text"] == "Invoice page one"


def test_inventory_report_single_chunk() -> None:
    record = {
        "doc_id": "inventory_reports__StockReport_2018_01_5",
        "source_path": "inventory_reports/StockReport_2018-01_5.pdf",
        "doc_type": "inventory_report",
        "order_id": None,
        "period": "2018-01",
        "pages": [{"page": 1, "text": "Stock Report for 2018-01"}],
        "full_text": "",
    }
    chunks = chunk_document(record)
    assert len(chunks) == 1
    assert chunks[0]["chunk_id"] == "inventory_reports__StockReport_2018_01_5__p1"
    assert chunks[0]["period"] == "2018-01"


def test_contract_boilerplate_stripped() -> None:
    raw = "Page 2 sur 71\nTOTALENERGIES - All rights reserved\nSupply of goods clause."
    cleaned = clean_contract_page_text(raw)
    assert "TOTALENERGIES" not in cleaned
    assert "Supply of goods clause." in cleaned


def test_contract_page_chunks_strip_boilerplate() -> None:
    record = {
        "doc_id": "contracts__master",
        "source_path": "contracts/master.pdf",
        "doc_type": "contract",
        "order_id": None,
        "period": None,
        "pages": [{"page": 3, "text": "Page 3 sur 71\nTOTALENERGIES footer\nSupply terms"}],
        "full_text": "",
    }
    chunks = chunk_document(record)
    assert chunks[0]["chunk_id"] == "contracts__master__p3"
    assert "Supply terms" in chunks[0]["text"]
    assert "TOTALENERGIES" not in chunks[0]["text"]


def test_document_text_falls_back_to_full_text() -> None:
    record = {
        "pages": [],
        "full_text": "Whole document text",
    }
    assert document_text(record) == "Whole document text"


def test_write_chunk_artifacts(tmp_path: Path) -> None:
    chunks = [
        {
            "chunk_id": "doc__p1",
            "doc_id": "doc",
            "source_path": "invoices/a.pdf",
            "doc_type": "invoice",
            "page": 1,
            "order_id": "1",
            "period": None,
            "text": "hello",
        },
    ]
    processed = tmp_path / "processed"
    write_chunk_artifacts(chunks=chunks, processed_dir=processed)
    loaded = json.loads((processed / "chunks.jsonl").read_text(encoding="utf-8"))
    assert loaded["chunk_id"] == "doc__p1"


def test_unknown_doc_type_single_chunk() -> None:
    record = {
        "doc_id": "contracts__master",
        "source_path": "contracts/master.pdf",
        "doc_type": "other",
        "order_id": None,
        "period": None,
        "pages": [],
        "full_text": "Fallback body",
    }
    chunks = chunk_document(record)
    assert len(chunks) == 1
    assert "Fallback body" in chunks[0]["text"]


def test_contract_without_pages_uses_full_text() -> None:
    record = {
        "doc_id": "contracts__master",
        "source_path": "contracts/master.pdf",
        "doc_type": "contract",
        "order_id": None,
        "period": None,
        "pages": [],
        "full_text": "Page 1 sur 71\nTOTALENERGIES\nSupply clause",
    }
    chunks = chunk_document(record)
    assert len(chunks) == 1
    assert "Supply clause" in chunks[0]["text"]
    assert "TOTALENERGIES" not in chunks[0]["text"]


@pytest.mark.integration
def test_build_chunks_on_corpus(data_dir: Path) -> None:
    discovery = discover_files(data_dir)
    records = [
        build_document_record(entry, extract_document(entry.absolute_path))
        for entry in discovery.entries
    ]
    chunks = build_chunks(records)
    assert len(chunks) > 45
    contract_chunks = [chunk for chunk in chunks if chunk["doc_type"] == "contract"]
    assert len(contract_chunks) > 1
