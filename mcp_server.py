#!/usr/bin/env python3
"""Procurement knowledge base MCP server (stdio transport)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from procurement.citations import build_citation, build_citation_from_chunk
from procurement.store import KnowledgeStore, missing_artifacts, truncate_document_text

PROJECT_ROOT = Path(__file__).resolve().parent
PROCESSED_DIR = PROJECT_ROOT / "processed"
INDEX_DIR = PROJECT_ROOT / "index"

DOCUMENT_LIST_FIELDS = (
    "doc_id",
    "source_path",
    "doc_type",
    "basename",
    "basename_collision",
    "order_id",
    "period",
    "category",
    "confidence",
    "extraction_method",
)

DOCUMENT_DETAIL_FIELDS = (
    "order_id",
    "order_date",
    "customer_id",
    "customer_name",
    "total_amount",
    "line_items",
    "field_provenance",
    "parse_warnings",
    "extraction_warnings",
    "ingest_warnings",
)


def _check_artifacts() -> None:
    """Fail fast if ingest has not been run."""
    missing = missing_artifacts(processed_dir=PROCESSED_DIR, index_dir=INDEX_DIR)
    if missing:
        raise FileNotFoundError(
            "Processed artifacts missing. Run `make ingest` or `uv run python ingest.py` first.\n"
            + "\n".join(f"  - {path}" for path in missing)
        )


def _load_store() -> KnowledgeStore:
    _check_artifacts()
    return KnowledgeStore.load(processed_dir=PROCESSED_DIR, index_dir=INDEX_DIR)


def _document_list_item(record: dict) -> dict:
    return {field: record.get(field) for field in DOCUMENT_LIST_FIELDS}


def _citations_for_document(record: dict, *, fields: tuple[str, ...] | None = None) -> list[dict]:
    citations: list[dict] = []
    for field in fields or ():
        if record.get(field) is not None:
            citations.append(build_citation(document=record, field=field, page=1))
    if not citations:
        citations.append(build_citation(document=record, page=1))
    return citations


def tool_search_documents(
    store: KnowledgeStore,
    query: str,
    doc_type: str | None = None,
    order_id: str | None = None,
    period: str | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Search indexed document text and return ranked hits with citations."""
    hits = store.search_documents(
        query,
        doc_type=doc_type,
        order_id=order_id,
        period=period,
        limit=limit,
    )
    results = []
    sources = []
    for hit in hits:
        document = store.get_document(hit["doc_id"])
        results.append(
            {
                "chunk_id": hit["chunk_id"],
                "doc_id": hit["doc_id"],
                "source_path": hit["source_path"],
                "doc_type": hit["doc_type"],
                "page": hit.get("page"),
                "order_id": hit.get("order_id"),
                "period": hit.get("period"),
                "snippet": hit.get("snippet"),
                "rank": hit.get("rank"),
            },
        )
        sources.append(
            build_citation_from_chunk(chunk_hit=hit, document=document),
        )
    return {
        "query": query,
        "count": len(results),
        "results": results,
        "sources": sources,
    }


def tool_list_documents(
    store: KnowledgeStore,
    doc_type: str | None = None,
    order_id: str | None = None,
    period: str | None = None,
) -> dict[str, Any]:
    """List documents filtered by metadata."""
    records = store.list_documents(doc_type=doc_type, order_id=order_id, period=period)
    sources = [build_citation(document=record, page=1) for record in records]
    return {
        "count": len(records),
        "documents": [_document_list_item(record) for record in records],
        "sources": sources,
    }


def tool_get_document(
    store: KnowledgeStore,
    doc_id: str,
    include_text: bool = False,
    max_text_chars: int = 2000,
) -> dict[str, Any]:
    """Return one document record by doc_id."""
    record = store.get_document(doc_id)
    if record is None:
        return {"error": f"Document not found: {doc_id}", "sources": []}

    payload = _document_list_item(record)
    for field in DOCUMENT_DETAIL_FIELDS:
        if field in record:
            payload[field] = record[field]

    if include_text:
        text_record = (
            record
            if max_text_chars <= 0
            else truncate_document_text(
                record,
                max_chars=max_text_chars,
            )
        )
        payload["full_text"] = text_record.get("full_text")
        payload["pages"] = text_record.get("pages")
        payload["text_truncated"] = text_record.get("text_truncated", False)

    return {
        "document": payload,
        "sources": _citations_for_document(
            record,
            fields=("order_id", "total_amount"),
        ),
    }


def tool_find_document_gaps(store: KnowledgeStore, gap_type: str) -> dict[str, Any]:
    """Return ids for a catalog gap list."""
    try:
        ids = store.get_gaps(gap_type)
    except ValueError as exc:
        return {"error": str(exc), "sources": []}

    sources: list[dict] = []
    if gap_type == "invoices_missing_po":
        for order in ids:
            for document in store.list_documents(order_id=order, doc_type="invoice"):
                sources.append(build_citation(document=document, field="order_id", page=1))
    elif gap_type == "pos_missing_invoice":
        for order in ids:
            for document in store.list_documents(order_id=order, doc_type="purchase_order"):
                sources.append(build_citation(document=document, field="order_id", page=1))
    elif gap_type == "scanned_invoices_excluded_from_order_index":
        for doc_id in ids:
            record = store.get_document(doc_id)
            if record is not None:
                sources.append(build_citation(document=record, page=1))

    return {
        "gap_type": gap_type,
        "count": len(ids),
        "ids": ids,
        "sources": sources,
    }


def tool_compare_order_documents(store: KnowledgeStore, order_id: str) -> dict[str, Any]:
    """Return a precomputed order comparison with field-level citations."""
    comparison = store.get_comparison(order_id)
    if comparison is None:
        return {"error": f"No comparison found for order_id: {order_id}", "sources": []}

    sources: list[dict] = []
    for doc_id in comparison.get("doc_ids", []):
        document = store.get_document(doc_id)
        if document is None:
            continue
        if document.get("total_amount") is not None:
            sources.append(build_citation(document=document, field="total_amount", page=1))
        if document.get("order_id") is not None:
            sources.append(build_citation(document=document, field="order_id", page=1))

    return {
        "order_id": order_id,
        "comparison": comparison,
        "sources": sources,
    }


def tool_get_knowledge_base_summary(store: KnowledgeStore) -> dict[str, Any]:
    """Return corpus-level counts and metadata."""
    return {
        "summary": store.summary(),
        "sources": [],
    }


def create_server():
    """Create and configure the FastMCP server."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise ImportError("Install dependencies: uv sync --all-groups") from exc

    store = _load_store()

    mcp = FastMCP(
        "procurement-knowledge",
        instructions=(
            "Procurement and inventory knowledge base. Use tool results and sources[] "
            "for grounded answers. Cite source_path and page; disclose low-confidence fields."
        ),
    )

    @mcp.tool()
    def search_documents(
        query: str,
        doc_type: str | None = None,
        order_id: str | None = None,
        period: str | None = None,
        limit: int = 10,
    ) -> dict:
        """Search document text via FTS with optional metadata filters."""
        return tool_search_documents(
            store,
            query,
            doc_type=doc_type,
            order_id=order_id,
            period=period,
            limit=limit,
        )

    @mcp.tool()
    def list_documents(
        doc_type: str | None = None,
        order_id: str | None = None,
        period: str | None = None,
    ) -> dict:
        """List documents by doc_type, order_id, or inventory period."""
        return tool_list_documents(
            store,
            doc_type=doc_type,
            order_id=order_id,
            period=period,
        )

    @mcp.tool()
    def get_document(
        doc_id: str,
        include_text: bool = False,
        max_text_chars: int = 2000,
    ) -> dict:
        """Get one document by doc_id. Text is omitted unless include_text is true."""
        return tool_get_document(
            store,
            doc_id,
            include_text=include_text,
            max_text_chars=max_text_chars,
        )

    @mcp.tool()
    def find_document_gaps(gap_type: str) -> dict:
        """Return ids for a catalog gap list (e.g. invoices_missing_po)."""
        return tool_find_document_gaps(store, gap_type)

    @mcp.tool()
    def compare_order_documents(order_id: str) -> dict:
        """Compare invoice, purchase order, and shipping documents for an order."""
        return tool_compare_order_documents(store, order_id)

    @mcp.tool()
    def get_knowledge_base_summary() -> dict:
        """Return corpus counts, inventory periods, and ingest metadata."""
        return tool_get_knowledge_base_summary(store)

    return mcp


def main() -> int:
    try:
        mcp = create_server()
        mcp.run(transport="stdio")
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
