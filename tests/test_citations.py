"""Tests for procurement.citations."""

from __future__ import annotations

from procurement.citations import (
    build_citation,
    build_citation_from_chunk,
    format_citation_label,
)


def _sample_document() -> dict:
    return {
        "doc_id": "invoices__invoice_10687",
        "source_path": "invoices/invoice_10687.pdf",
        "doc_type": "invoice",
        "order_id": "10687",
        "total_amount": 6201.9,
        "extraction_method": "pymupdf",
        "confidence": 0.9,
        "field_provenance": {"order_id": "body", "total_amount": "body"},
    }


def test_build_citation_for_field() -> None:
    citation = build_citation(
        document=_sample_document(),
        field="total_amount",
        page=1,
    )
    assert citation["doc_id"] == "invoices__invoice_10687"
    assert citation["value"] == 6201.9
    assert citation["field_provenance"] == "body"
    assert "total_amount=6201.9" in citation["citation_label"]
    assert " | " in citation["citation_label"]


def test_build_citation_from_chunk_with_document() -> None:
    citation = build_citation_from_chunk(
        chunk_hit={
            "chunk_id": "invoices__invoice_1__p1",
            "doc_id": "invoices__invoice_1",
            "source_path": "invoices/invoice_1.pdf",
            "doc_type": "invoice",
            "page": 1,
            "snippet": "TotalPrice 10",
        },
        document=_sample_document(),
    )
    assert citation["confidence"] == 0.9


def test_build_citation_from_chunk_without_document() -> None:
    citation = build_citation_from_chunk(
        chunk_hit={
            "chunk_id": "contracts__master__p3",
            "doc_id": "contracts__master",
            "source_path": "contracts/master.pdf",
            "doc_type": "contract",
            "page": 3,
            "snippet": "Supply of [goods]",
        },
    )
    assert citation["chunk_id"] == "contracts__master__p3"
    assert "Supply of [goods]" in citation["citation_label"]


def test_format_citation_label_truncates_long_snippet() -> None:
    long_snippet = "x" * 120
    label = format_citation_label(
        {
            "doc_type": "contract",
            "source_path": "contracts/master.pdf",
            "page": 2,
            "snippet": long_snippet,
        },
    )
    assert "..." in label
    assert len(label.split(" | ")[-1]) == 80
