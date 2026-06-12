"""Tests for procurement.index."""

from __future__ import annotations

from pathlib import Path

import pytest

from procurement.chunk import build_chunks
from procurement.discover import discover_files
from procurement.extract import extract_document
from procurement.index import KNOWLEDGE_DB_NAME, build_search_index, search_chunks
from procurement.model import build_document_record

pytestmark = pytest.mark.integration


def _corpus_chunks(data_dir: Path) -> list[dict]:
    discovery = discover_files(data_dir)
    records = [
        build_document_record(entry, extract_document(entry.absolute_path))
        for entry in discovery.entries
    ]
    return build_chunks(records)


def test_build_search_index_and_query_contract_terms(data_dir: Path, tmp_path: Path) -> None:
    chunks = _corpus_chunks(data_dir)
    index_dir = tmp_path / "index"
    db_path = build_search_index(chunks=chunks, index_dir=index_dir)
    assert db_path.name == KNOWLEDGE_DB_NAME
    assert db_path.exists()

    hits = search_chunks(db_path, "supply goods", doc_type="contract", limit=5)
    assert hits
    assert hits[0]["doc_type"] == "contract"
    assert "supply" in hits[0]["snippet"].lower() or "goods" in hits[0]["snippet"].lower()


def test_search_chunks_filters_order_id(data_dir: Path, tmp_path: Path) -> None:
    chunks = _corpus_chunks(data_dir)
    db_path = build_search_index(chunks=chunks, index_dir=tmp_path / "index")
    hits = search_chunks(db_path, "invoice", order_id="10687", limit=5)
    assert hits
    assert all(hit.get("order_id") == "10687" for hit in hits)


def test_search_chunks_filters_period(data_dir: Path, tmp_path: Path) -> None:
    chunks = _corpus_chunks(data_dir)
    db_path = build_search_index(chunks=chunks, index_dir=tmp_path / "index")
    hits = search_chunks(db_path, "stock", period="2018-01", limit=5)
    assert hits
    assert all(hit.get("period") == "2018-01" for hit in hits)


def test_build_search_index_rebuilds_existing_db(data_dir: Path, tmp_path: Path) -> None:
    chunks = _corpus_chunks(data_dir)
    index_dir = tmp_path / "index"
    first = build_search_index(chunks=chunks[:10], index_dir=index_dir)
    second = build_search_index(chunks=chunks, index_dir=index_dir)
    assert first == second
    hits = search_chunks(second, "invoice", limit=3)
    assert hits
