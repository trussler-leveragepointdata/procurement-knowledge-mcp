"""Cross-document matching: catalog.json and order_comparisons.json (cap 7)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from procurement.discover import DiscoverResult
from procurement.model import ORDER_INDEX_METADATA_KEY

TOTAL_TOLERANCE = 0.01
EXPECTED_ORDER_DOC_TYPES = ("invoice", "purchase_order", "shipping_order")
MISSING_STATUS_BY_TYPE = {
    "purchase_order": "missing_purchase_order",
    "invoice": "missing_invoice",
    "shipping_order": "missing_shipping_order",
}


def build_comparisons(
    *,
    records: list[dict],
    order_index: dict,
    discovery: DiscoverResult | None = None,
) -> tuple[dict, dict]:
    """Build catalog.json and order_comparisons.json payloads."""
    records_by_id = {record["doc_id"]: record for record in records}
    order_comparisons: dict[str, dict] = {}

    order_ids = sorted(key for key in order_index if not key.startswith("_"))
    for order_id in order_ids:
        doc_ids = order_index[order_id]
        order_comparisons[order_id] = compare_order(order_id, doc_ids, records_by_id)

    catalog = build_catalog(
        records=records,
        order_comparisons=order_comparisons,
        order_index=order_index,
        discovery=discovery,
    )
    return catalog, order_comparisons


def write_compare_artifacts(
    *,
    catalog: dict,
    order_comparisons: dict,
    processed_dir: Path,
) -> None:
    """Write catalog.json and order_comparisons.json under processed_dir."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    catalog_path = processed_dir / "catalog.json"
    comparisons_path = processed_dir / "order_comparisons.json"

    with catalog_path.open("w", encoding="utf-8") as handle:
        json.dump(catalog, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    with comparisons_path.open("w", encoding="utf-8") as handle:
        json.dump(order_comparisons, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def build_catalog(
    *,
    records: list[dict],
    order_comparisons: dict[str, dict],
    order_index: dict,
    discovery: DiscoverResult | None,
) -> dict:
    """Assemble corpus-level catalog metadata and gap lists."""
    document_counts: dict[str, int] = defaultdict(int)
    path_registry: dict[str, str] = {}
    inventory_reports: list[dict] = []

    for record in records:
        document_counts[record["doc_type"]] += 1
        path_registry[record["doc_id"]] = record["source_path"]
        if record["doc_type"] == "inventory_report":
            inventory_reports.append(
                {
                    "doc_id": record["doc_id"],
                    "source_path": record["source_path"],
                    "period": record.get("period"),
                    "category": record.get("category"),
                },
            )

    invoices_missing_po: list[str] = []
    pos_missing_invoice: list[str] = []
    orders_with_complete_set: list[str] = []

    for order_id, comparison in sorted(order_comparisons.items()):
        present = set(comparison["documents_present"])
        if "invoice" in present and "purchase_order" not in present:
            invoices_missing_po.append(order_id)
        if "purchase_order" in present and "invoice" not in present:
            pos_missing_invoice.append(order_id)
        if comparison["document_set_complete"]:
            orders_with_complete_set.append(order_id)

    metadata = order_index.get(ORDER_INDEX_METADATA_KEY, {})
    excluded = metadata.get("scanned_invoices_excluded_from_order_index", [])

    return {
        "ingest_metadata": {
            "generated_at": datetime.now(UTC).isoformat(),
            "document_count": len(records),
        },
        "document_counts": dict(sorted(document_counts.items())),
        "path_registry": dict(sorted(path_registry.items())),
        "duplicate_basenames": dict(discovery.basename_index) if discovery else {},
        "inventory_reports": sorted(inventory_reports, key=lambda row: row.get("period") or ""),
        "invoices_missing_po": invoices_missing_po,
        "pos_missing_invoice": pos_missing_invoice,
        "orders_with_complete_set": orders_with_complete_set,
        "scanned_invoices_excluded_from_order_index": excluded,
        "tentative_links": {},
    }


def compare_order(order_id: str, doc_ids: list[str], records_by_id: dict[str, dict]) -> dict:
    """Compare all documents linked to a single order_id."""
    docs_by_type = group_docs_by_type(doc_ids, records_by_id)
    documents_present = [
        doc_type for doc_type in EXPECTED_ORDER_DOC_TYPES if doc_type in docs_by_type
    ]
    documents_missing = [
        doc_type for doc_type in EXPECTED_ORDER_DOC_TYPES if doc_type not in docs_by_type
    ]
    document_set_complete = not documents_missing

    totals = {
        doc_type: document_total(docs_by_type[doc_type]) if doc_type in docs_by_type else None
        for doc_type in EXPECTED_ORDER_DOC_TYPES
    }
    totals_match_flag = totals_match(totals)
    totals["totals_match"] = totals_match_flag

    line_item_mismatches = compare_line_items(docs_by_type)
    overall_status = determine_overall_status(
        documents_missing=documents_missing,
        totals_match=totals_match_flag,
        line_item_mismatches=line_item_mismatches,
        document_set_complete=document_set_complete,
    )
    summary = build_summary(
        order_id=order_id,
        overall_status=overall_status,
        documents_missing=documents_missing,
        totals_match=totals_match_flag,
        line_item_mismatches=line_item_mismatches,
    )

    return {
        "order_id": order_id,
        "doc_ids": sorted(doc_ids),
        "documents_present": documents_present,
        "documents_missing": documents_missing,
        "document_set_complete": document_set_complete,
        "totals": totals,
        "line_item_mismatches": line_item_mismatches,
        "overall_status": overall_status,
        "summary": summary,
    }


def group_docs_by_type(doc_ids: list[str], records_by_id: dict[str, dict]) -> dict[str, dict]:
    """Map doc_type to record for an order (first wins if duplicates)."""
    docs_by_type: dict[str, dict] = {}
    for doc_id in doc_ids:
        record = records_by_id[doc_id]
        docs_by_type.setdefault(record["doc_type"], record)
    return docs_by_type


def document_total(record: dict) -> float | None:
    """Return document total from parsed field or line-item sum."""
    total_amount = record.get("total_amount")
    if total_amount is not None:
        return float(total_amount)

    line_items = record.get("line_items") or []
    if not line_items:
        return None

    return float(
        sum(
            float(item.get("quantity", 0)) * float(item.get("unit_price", 0)) for item in line_items
        ),
    )


def totals_match(totals: dict) -> bool:
    """Return True when all non-null order totals agree within tolerance."""
    values = [
        totals[doc_type]
        for doc_type in EXPECTED_ORDER_DOC_TYPES
        if totals.get(doc_type) is not None
    ]
    if len(values) < 2:
        return True
    first = values[0]
    return all(abs(value - first) <= TOTAL_TOLERANCE for value in values[1:])


def compare_line_items(docs_by_type: dict[str, dict]) -> list[dict]:
    """Find quantity/price mismatches across document types for an order."""
    keys_by_type: dict[str, dict[str, dict]] = {}
    for doc_type, record in docs_by_type.items():
        if doc_type not in EXPECTED_ORDER_DOC_TYPES:
            continue
        keys_by_type[doc_type] = {
            product_key(item): item for item in record.get("line_items") or []
        }

    present_types = [doc_type for doc_type in EXPECTED_ORDER_DOC_TYPES if doc_type in keys_by_type]
    if len(present_types) < 2:
        return []

    mismatches: list[dict] = []
    all_keys: set[str] = set()
    for items in keys_by_type.values():
        all_keys.update(items)

    for key in sorted(all_keys):
        rows: dict[str, dict] = {}
        skip = False
        for doc_type in present_types:
            row = keys_by_type[doc_type].get(key)
            if row is None:
                skip = True
                break
            rows[doc_type] = row
        if skip:
            continue
        quantity_values = {doc_type: rows[doc_type]["quantity"] for doc_type in present_types}
        price_values = {doc_type: rows[doc_type]["unit_price"] for doc_type in present_types}
        if len(set(quantity_values.values())) > 1:
            mismatches.append(
                {
                    "product_key": key,
                    "field": "quantity",
                    "values": quantity_values,
                },
            )
        if len({round(price, 2) for price in price_values.values()}) > 1:
            if not amounts_close(price_values.values()):
                mismatches.append(
                    {
                        "product_key": key,
                        "field": "unit_price",
                        "values": price_values,
                    },
                )
    return mismatches


def determine_overall_status(
    *,
    documents_missing: list[str],
    totals_match: bool,
    line_item_mismatches: list[dict],
    document_set_complete: bool,
) -> str:
    """Pick the highest-priority status for an order comparison."""
    for doc_type in EXPECTED_ORDER_DOC_TYPES:
        if doc_type in documents_missing:
            return MISSING_STATUS_BY_TYPE[doc_type]
    if not totals_match:
        return "total_mismatch"
    if line_item_mismatches:
        return "line_item_mismatch"
    if document_set_complete:
        return "complete_match"
    return "complete_match"


def build_summary(
    *,
    order_id: str,
    overall_status: str,
    documents_missing: list[str],
    totals_match: bool,
    line_item_mismatches: list[dict],
) -> str:
    """Build a short human-readable comparison summary."""
    if overall_status == "missing_purchase_order":
        if totals_match:
            return f"Order {order_id}: invoice and shipping totals match; purchase order missing."
        return f"Order {order_id}: purchase order missing."
    if overall_status.startswith("missing_"):
        missing = overall_status.removeprefix("missing_").replace("_", " ")
        return f"Order {order_id}: {missing} missing."
    if overall_status == "total_mismatch":
        return f"Order {order_id}: totals do not match across documents."
    if overall_status == "line_item_mismatch":
        count = len(line_item_mismatches)
        return f"Order {order_id}: {count} line item mismatch(es) across documents."
    return f"Order {order_id}: complete document set with matching totals and line items."


def product_key(item: dict) -> str:
    """Build a stable key for line-item matching."""
    product_id = item.get("product_id")
    if product_id:
        return f"id:{product_id}"
    return f"name:{normalize_product_name(str(item.get('product_name', '')))}"


def normalize_product_name(name: str) -> str:
    """Normalize product names for fuzzy matching."""
    return re.sub(r"\s+", " ", name.casefold()).strip()


def amounts_close(values) -> bool:
    """Return False when any value differs beyond tolerance."""
    values_list = list(values)
    if len(values_list) < 2:
        return True
    first = float(values_list[0])
    return all(abs(float(value) - first) <= TOTAL_TOLERANCE for value in values_list[1:])
