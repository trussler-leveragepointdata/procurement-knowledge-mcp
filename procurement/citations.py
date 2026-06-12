"""Unified citation builder for MCP tool responses (cap 6)."""

from __future__ import annotations

from typing import Any

CITATION_FIELDS = (
    "doc_id",
    "source_path",
    "doc_type",
    "page",
    "chunk_id",
    "field",
    "value",
    "snippet",
    "field_provenance",
    "extraction_method",
    "confidence",
    "citation_label",
)


def build_citation(
    *,
    document: dict,
    field: str | None = None,
    value: Any = None,
    page: int | None = None,
    chunk_id: str | None = None,
    snippet: str | None = None,
) -> dict:
    """Build a canonical citation dict from a document record and optional evidence."""
    provenance = None
    if field:
        provenance = document.get("field_provenance", {}).get(field)
        if value is None:
            value = document.get(field)

    citation = {
        "doc_id": document["doc_id"],
        "source_path": document["source_path"],
        "doc_type": document["doc_type"],
        "page": page,
        "chunk_id": chunk_id,
        "field": field,
        "value": value,
        "snippet": snippet,
        "field_provenance": provenance,
        "extraction_method": document.get("extraction_method"),
        "confidence": document.get("confidence"),
        "citation_label": "",
    }
    citation["citation_label"] = format_citation_label(citation)
    return citation


def build_citation_from_chunk(
    *,
    chunk_hit: dict,
    document: dict | None = None,
) -> dict:
    """Build a citation from an FTS chunk hit and optional document record."""
    base = document or {
        "doc_id": chunk_hit["doc_id"],
        "source_path": chunk_hit["source_path"],
        "doc_type": chunk_hit["doc_type"],
        "extraction_method": None,
        "confidence": None,
        "field_provenance": {},
    }
    return build_citation(
        document=base,
        page=chunk_hit.get("page"),
        chunk_id=chunk_hit.get("chunk_id"),
        snippet=chunk_hit.get("snippet"),
    )


def format_citation_label(citation: dict) -> str:
    """Return a short human-readable citation label."""
    doc_type = citation.get("doc_type") or "document"
    source_path = citation.get("source_path") or citation.get("doc_id") or "unknown"
    parts = [doc_type, source_path]

    page = citation.get("page")
    if page is not None:
        parts.append(f"p.{page}")

    field = citation.get("field")
    if field:
        parts.append(f"{field}={citation.get('value')}")
    elif citation.get("snippet"):
        excerpt = str(citation["snippet"]).replace("\n", " ").strip()
        if len(excerpt) > 80:
            excerpt = f"{excerpt[:77]}..."
        parts.append(excerpt)

    return " | ".join(parts)
