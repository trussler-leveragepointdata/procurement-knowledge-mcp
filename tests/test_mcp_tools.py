"""Tests for MCP tool payloads."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

import ingest
import mcp_server
from procurement.store import KnowledgeStore


@pytest.fixture
def knowledge_store(
    data_dir: Path,
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> KnowledgeStore:
    request.applymarker(pytest.mark.integration)
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    ingest.run_ingest(data_dir=data_dir, processed_dir=processed, index_dir=index)
    return KnowledgeStore.load(processed_dir=processed, index_dir=index)


def test_find_document_gaps_invoices_missing_po(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_find_document_gaps(knowledge_store, "invoices_missing_po")
    assert set(payload["ids"]) >= {"10436", "10687", "10839"}
    assert payload["sources"]


def test_compare_order_documents_10687(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_compare_order_documents(knowledge_store, "10687")
    assert payload["comparison"]["overall_status"] == "missing_purchase_order"
    assert any(source["field"] == "total_amount" for source in payload["sources"])


def test_search_documents_contract_terms(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_search_documents(
        knowledge_store,
        "supply goods",
        doc_type="contract",
        limit=3,
    )
    assert payload["count"] > 0
    assert payload["results"][0]["doc_type"] == "contract"
    assert payload["sources"][0]["snippet"]


def test_list_documents_for_order_10687(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_list_documents(knowledge_store, order_id="10687")
    doc_types = {doc["doc_type"] for doc in payload["documents"]}
    assert doc_types >= {"invoice", "shipping_order"}
    assert len(payload["sources"]) == payload["count"]


def test_get_document_not_found(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_get_document(knowledge_store, "missing__doc")
    assert "error" in payload
    assert payload["sources"] == []


def test_get_document_with_text(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_get_document(
        knowledge_store,
        "invoices__invoice_10687",
        include_text=True,
        max_text_chars=500,
    )
    assert payload["document"]["doc_id"] == "invoices__invoice_10687"
    assert payload["document"]["full_text"]
    assert payload["sources"]


def test_get_document_full_text_without_truncation(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_get_document(
        knowledge_store,
        "invoices__invoice_10687",
        include_text=True,
        max_text_chars=0,
    )
    assert payload["document"]["text_truncated"] is False


def test_find_document_gaps_unknown_type(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_find_document_gaps(knowledge_store, "unknown")
    assert "error" in payload


def test_compare_order_documents_missing(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_compare_order_documents(knowledge_store, "99999")
    assert "error" in payload


def test_get_knowledge_base_summary(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_get_knowledge_base_summary(knowledge_store)
    assert payload["summary"]["document_count"] == 45
    assert payload["sources"] == []


def test_citations_for_document_fallback() -> None:
    record = {
        "doc_id": "invoices__batch1_1486",
        "source_path": "invoices/batch1-1486.jpg",
        "doc_type": "invoice",
        "extraction_method": "ocr",
        "confidence": 0.2,
        "field_provenance": {},
    }
    citations = mcp_server._citations_for_document(
        record,
        fields=("order_id", "total_amount"),
    )
    assert len(citations) == 1
    assert citations[0]["page"] == 1


def test_find_document_gaps_scanned_invoices(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_find_document_gaps(
        knowledge_store,
        "scanned_invoices_excluded_from_order_index",
    )
    assert payload["count"] == 5
    assert len(payload["sources"]) == 5


def test_compare_skips_missing_documents() -> None:
    class FakeStore:
        def get_comparison(self, order_id: str) -> dict:
            return {"doc_ids": ["missing", "present"]}

        def get_document(self, doc_id: str) -> dict | None:
            if doc_id == "missing":
                return None
            return {
                "doc_id": "present",
                "source_path": "invoices/invoice_1.pdf",
                "doc_type": "invoice",
                "order_id": "1",
                "total_amount": 10.0,
                "field_provenance": {"order_id": "body", "total_amount": "body"},
                "extraction_method": "pymupdf",
                "confidence": 0.9,
            }

    payload = mcp_server.tool_compare_order_documents(FakeStore(), "1")
    assert len(payload["sources"]) == 2


def test_find_document_gaps_pos_missing_invoice(knowledge_store: KnowledgeStore) -> None:
    payload = mcp_server.tool_find_document_gaps(knowledge_store, "pos_missing_invoice")
    assert payload["count"] > 0
    assert payload["sources"]


@pytest.mark.integration
def test_mcp_server_tools_end_to_end(
    data_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip("mcp")
    processed = tmp_path / "processed"
    index = tmp_path / "index"
    ingest.run_ingest(data_dir=data_dir, processed_dir=processed, index_dir=index)
    monkeypatch.setattr(mcp_server, "PROCESSED_DIR", processed)
    monkeypatch.setattr(mcp_server, "INDEX_DIR", index)

    server = mcp_server.create_server()
    tool_calls = [
        ("search_documents", {"query": "supply goods", "doc_type": "contract", "limit": 2}),
        ("list_documents", {"order_id": "10687"}),
        ("get_document", {"doc_id": "invoices__invoice_10687"}),
        ("find_document_gaps", {"gap_type": "invoices_missing_po"}),
        ("compare_order_documents", {"order_id": "10687"}),
        ("get_knowledge_base_summary", {}),
    ]
    for tool_name, arguments in tool_calls:
        result = asyncio.run(server.call_tool(tool_name, arguments))
        payload = json.loads(result[0].text)
        assert "sources" in payload
    gaps = json.loads(
        asyncio.run(
            server.call_tool("find_document_gaps", {"gap_type": "invoices_missing_po"}),
        )[0].text,
    )
    assert "10687" in gaps["ids"]
