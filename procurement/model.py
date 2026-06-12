"""Build documents.jsonl and order_index.json (cap 3)."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from procurement.discover import DiscoverEntry
from procurement.extract import ExtractResult
from procurement.parse import compute_confidence, parse_fields

ORDER_INDEX_METADATA_KEY = "_ingest_metadata"


def build_document_record(entry: DiscoverEntry, extract: ExtractResult) -> dict:
    """Merge discover, extract, and parse into one JSON-serializable document."""
    parsed = parse_fields(
        doc_type=entry.doc_type,
        basename=entry.basename,
        full_text=extract.full_text,
        extraction_method=extract.extraction_method,
    )
    confidence = compute_confidence(
        parsed,
        extraction_method=extract.extraction_method,
        extraction_warnings=extract.extraction_warnings,
    )
    return {
        "doc_id": entry.doc_id,
        "source_path": entry.source_path,
        "basename": entry.basename,
        "doc_type": entry.doc_type,
        "basename_collision": entry.basename_collision,
        "ingest_warnings": list(entry.ingest_warnings),
        "extraction_method": extract.extraction_method,
        "extraction_warnings": list(extract.extraction_warnings),
        "confidence": confidence,
        "order_id": parsed.order_id,
        "order_date": parsed.order_date,
        "customer_id": parsed.customer_id,
        "customer_name": parsed.customer_name,
        "total_amount": parsed.total_amount,
        "period": parsed.period,
        "category": parsed.category,
        "line_items": parsed.line_items,
        "field_provenance": parsed.field_provenance,
        "parse_warnings": list(parsed.parse_warnings),
        "full_text": extract.full_text,
        "pages": [{"page": page.page, "text": page.text} for page in extract.pages],
    }


def build_order_index(records: list[dict]) -> dict:
    """Build content-derived order_id index and ingest metadata."""
    orders: dict[str, list[str]] = defaultdict(list)
    excluded: list[str] = []

    for record in records:
        order_id = record.get("order_id")
        if not order_id:
            if record.get("doc_type") == "invoice" and record.get("extraction_method") == "ocr":
                excluded.append(record["doc_id"])
            continue

        provenance = record.get("field_provenance", {}).get("order_id")
        if provenance not in ("body", "ocr"):
            if record.get("doc_type") == "invoice" and record.get("extraction_method") == "ocr":
                excluded.append(record["doc_id"])
            continue

        doc_id = record["doc_id"]
        if doc_id not in orders[order_id]:
            orders[order_id].append(doc_id)

    payload: dict = {order_id: sorted(doc_ids) for order_id, doc_ids in sorted(orders.items())}
    payload[ORDER_INDEX_METADATA_KEY] = {
        "scanned_invoices_excluded_from_order_index": sorted(set(excluded)),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    return payload


def write_model_artifacts(
    *,
    records: list[dict],
    order_index: dict,
    processed_dir: Path,
) -> None:
    """Write documents.jsonl and order_index.json under processed_dir."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    documents_path = processed_dir / "documents.jsonl"
    order_index_path = processed_dir / "order_index.json"

    with documents_path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    with order_index_path.open("w", encoding="utf-8") as handle:
        json.dump(order_index, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
