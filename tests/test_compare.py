"""Tests for procurement.compare."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from procurement.compare import (
    amounts_close,
    build_comparisons,
    build_summary,
    compare_line_items,
    compare_order,
    determine_overall_status,
    document_total,
    group_docs_by_type,
    normalize_product_name,
    product_key,
    totals_match,
    write_compare_artifacts,
)
from procurement.discover import discover_files
from procurement.extract import extract_document
from procurement.model import build_document_record, build_order_index


def _corpus_records_and_index(data_dir: Path) -> tuple[list[dict], dict]:
    discovery = discover_files(data_dir)
    records = [
        build_document_record(entry, extract_document(entry.absolute_path))
        for entry in discovery.entries
    ]
    order_index = build_order_index(records)
    return records, order_index, discovery


@pytest.mark.integration
def test_invoices_missing_po_on_corpus(data_dir: Path) -> None:
    records, order_index, discovery = _corpus_records_and_index(data_dir)
    catalog, _ = build_comparisons(records=records, order_index=order_index, discovery=discovery)
    assert set(catalog["invoices_missing_po"]) >= {"10436", "10687", "10839"}


@pytest.mark.integration
def test_order_10687_missing_po_with_matching_totals(data_dir: Path) -> None:
    records, order_index, discovery = _corpus_records_and_index(data_dir)
    _, comparisons = build_comparisons(
        records=records,
        order_index=order_index,
        discovery=discovery,
    )
    comparison = comparisons["10687"]
    assert comparison["overall_status"] == "missing_purchase_order"
    assert comparison["totals"]["totals_match"] is True
    assert comparison["totals"]["invoice"] == pytest.approx(6201.9)
    assert "purchase order missing" in comparison["summary"]


@pytest.mark.integration
def test_order_10248_complete_set(data_dir: Path) -> None:
    records, order_index, discovery = _corpus_records_and_index(data_dir)
    catalog, comparisons = build_comparisons(
        records=records,
        order_index=order_index,
        discovery=discovery,
    )
    assert "10248" in catalog["orders_with_complete_set"]
    assert comparisons["10248"]["document_set_complete"] is True
    assert comparisons["10248"]["overall_status"] == "complete_match"


def test_po_total_computed_from_line_items() -> None:
    record = {
        "total_amount": None,
        "line_items": [
            {"quantity": 2, "unit_price": 10.0},
            {"quantity": 1, "unit_price": 5.5},
        ],
    }
    assert document_total(record) == pytest.approx(25.5)


@pytest.mark.integration
def test_write_compare_artifacts(tmp_path: Path, data_dir: Path) -> None:
    records, order_index, discovery = _corpus_records_and_index(data_dir)
    catalog, comparisons = build_comparisons(
        records=records,
        order_index=order_index,
        discovery=discovery,
    )
    processed = tmp_path / "processed"
    write_compare_artifacts(catalog=catalog, order_comparisons=comparisons, processed_dir=processed)
    loaded_catalog = json.loads((processed / "catalog.json").read_text(encoding="utf-8"))
    comparisons_path = processed / "order_comparisons.json"
    loaded_comparisons = json.loads(comparisons_path.read_text(encoding="utf-8"))
    assert loaded_catalog["ingest_metadata"]["document_count"] == 45
    assert "10687" in loaded_comparisons


def test_line_item_mismatch_detected() -> None:
    line_item = {"product_id": "1", "product_name": "Widget", "quantity": 2, "unit_price": 10.0}
    docs_by_type = {
        "invoice": {"line_items": [line_item]},
        "shipping_order": {
            "line_items": [
                {**line_item, "quantity": 3},
            ],
        },
    }
    mismatches = compare_line_items(docs_by_type)
    assert any(m["field"] == "quantity" for m in mismatches)
    status = determine_overall_status(
        documents_missing=[],
        totals_match=True,
        line_item_mismatches=mismatches,
        document_set_complete=True,
    )
    assert status == "line_item_mismatch"
    assert "line item mismatch" in build_summary(
        order_id="1",
        overall_status=status,
        documents_missing=[],
        totals_match=True,
        line_item_mismatches=mismatches,
    )


def test_total_mismatch_status() -> None:
    status = determine_overall_status(
        documents_missing=[],
        totals_match=False,
        line_item_mismatches=[],
        document_set_complete=True,
    )
    assert status == "total_mismatch"
    assert "totals do not match" in build_summary(
        order_id="1",
        overall_status=status,
        documents_missing=[],
        totals_match=False,
        line_item_mismatches=[],
    )


@pytest.mark.integration
def test_catalog_inventory_reports(data_dir: Path) -> None:
    records, order_index, discovery = _corpus_records_and_index(data_dir)
    catalog, _ = build_comparisons(records=records, order_index=order_index, discovery=discovery)
    assert len(catalog["inventory_reports"]) == 7


def test_compare_order_helpers() -> None:
    records_by_id = {
        "a": {"doc_type": "invoice", "total_amount": 10.0, "line_items": []},
        "b": {"doc_type": "shipping_order", "total_amount": 10.0, "line_items": []},
    }
    grouped = group_docs_by_type(["a", "b"], records_by_id)
    assert set(grouped) == {"invoice", "shipping_order"}
    assert totals_match(
        {"invoice": 10.0, "purchase_order": None, "shipping_order": 10.0, "totals_match": False},
    )
    assert product_key({"product_id": "9", "product_name": "X"}) == "id:9"
    assert product_key({"product_id": None, "product_name": "Widget"}) == "name:widget"
    assert normalize_product_name("  Foo   Bar ") == "foo bar"
    assert amounts_close([10.0, 10.005]) is True
    assert amounts_close([10.0, 11.0]) is False


@pytest.mark.integration
def test_build_catalog_without_discovery(data_dir: Path) -> None:
    records, order_index, _ = _corpus_records_and_index(data_dir)
    catalog, _ = build_comparisons(records=records, order_index=order_index, discovery=None)
    assert catalog["duplicate_basenames"] == {}


def test_missing_invoice_status() -> None:
    comparison = compare_order(
        "99",
        ["shipping_orders__order_99"],
        {
            "shipping_orders__order_99": {
                "doc_type": "shipping_order",
                "total_amount": 5.0,
                "line_items": [],
            },
        },
    )
    assert comparison["overall_status"] == "missing_invoice"
    assert "invoice missing" in comparison["summary"]


def test_document_total_without_line_items() -> None:
    assert document_total({"total_amount": None, "line_items": []}) is None


def test_compare_line_items_skips_non_order_doc_types() -> None:
    item = {"product_id": "1", "product_name": "X", "quantity": 1, "unit_price": 5.0}
    docs_by_type = {
        "invoice": {"line_items": [item]},
        "inventory_report": {"line_items": [{**item, "quantity": 9}]},
    }
    assert compare_line_items(docs_by_type) == []


def test_unit_price_mismatch_when_not_close() -> None:
    item = {"product_id": "1", "product_name": "X", "quantity": 1, "unit_price": 10.0}
    docs_by_type = {
        "invoice": {"line_items": [item]},
        "purchase_order": {"line_items": [{**item, "unit_price": 12.0}]},
    }
    mismatches = compare_line_items(docs_by_type)
    assert any(m["field"] == "unit_price" for m in mismatches)


def test_missing_po_summary_without_matching_totals() -> None:
    summary = build_summary(
        order_id="1",
        overall_status="missing_purchase_order",
        documents_missing=["purchase_order"],
        totals_match=False,
        line_item_mismatches=[],
    )
    assert summary == "Order 1: purchase order missing."


def test_complete_match_summary() -> None:
    summary = build_summary(
        order_id="42",
        overall_status="complete_match",
        documents_missing=[],
        totals_match=True,
        line_item_mismatches=[],
    )
    assert "complete document set" in summary


def test_amounts_close_single_value() -> None:
    assert amounts_close([10.0]) is True


def test_determine_overall_status_incomplete_set() -> None:
    status = determine_overall_status(
        documents_missing=[],
        totals_match=True,
        line_item_mismatches=[],
        document_set_complete=False,
    )
    assert status == "complete_match"
