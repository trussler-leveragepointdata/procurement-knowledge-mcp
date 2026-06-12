"""Tests for procurement.parse."""

from __future__ import annotations

from pathlib import Path

import pytest

from procurement.extract import extract_document
from procurement.parse import (
    ParsedFields,
    _parse_inventory_line_items,
    _parse_purchase_order_line_items,
    compute_confidence,
    parse_fields,
)


def test_parse_invoice_10687(data_dir: Path) -> None:
    text = extract_document(data_dir / "invoices" / "invoice_10687.pdf").full_text
    parsed = parse_fields(
        doc_type="invoice",
        basename="invoice_10687.pdf",
        full_text=text,
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "10687"
    assert parsed.field_provenance["order_id"] == "body"
    assert parsed.order_date == "2017-09-30"
    assert parsed.customer_id == "HUNGO"
    assert parsed.total_amount == pytest.approx(6201.9)
    assert len(parsed.line_items) == 3


def test_parse_purchase_order_10248(data_dir: Path) -> None:
    text = extract_document(data_dir / "purchase_orders" / "purchase_orders_10248.pdf").full_text
    parsed = parse_fields(
        doc_type="purchase_order",
        basename="purchase_orders_10248.pdf",
        full_text=text,
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "10248"
    assert parsed.field_provenance["order_id"] == "body"
    assert len(parsed.line_items) == 3


def test_parse_shipping_order_10687(data_dir: Path) -> None:
    text = extract_document(data_dir / "shipping_orders" / "order_10687.pdf").full_text
    parsed = parse_fields(
        doc_type="shipping_order",
        basename="order_10687.pdf",
        full_text=text,
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "10687"
    assert parsed.total_amount == pytest.approx(6201.9)
    assert len(parsed.line_items) == 3


def test_parse_inventory_report(data_dir: Path) -> None:
    text = extract_document(
        data_dir / "inventory_reports" / "StockReport_2018-01_5.pdf",
    ).full_text
    parsed = parse_fields(
        doc_type="inventory_report",
        basename="StockReport_2018-01_5.pdf",
        full_text=text,
        extraction_method="pymupdf",
    )
    assert parsed.period == "2018-01"
    assert parsed.category is not None
    assert "Grains" in parsed.category
    assert parsed.line_items


def test_filename_fallback_excluded_from_body_provenance() -> None:
    parsed = parse_fields(
        doc_type="invoice",
        basename="invoice_10436.pdf",
        full_text="Invoice\nCustomer ID: BLONP\n",
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "10436"
    assert parsed.field_provenance["order_id"] == "filename_fallback"


def test_parse_contract_returns_empty_fields() -> None:
    parsed = parse_fields(
        doc_type="contract",
        basename="contract.pdf",
        full_text="MASTER CONTRACT FOR SUPPLY OF GOODS",
        extraction_method="pymupdf",
    )
    assert parsed.order_id is None
    assert parsed.line_items == []


def test_parse_unknown_doc_type() -> None:
    parsed = parse_fields(
        doc_type="unknown",
        basename="x.pdf",
        full_text="",
        extraction_method="pymupdf",
    )
    assert any("unknown_doc_type" in warning for warning in parsed.parse_warnings)


def test_compute_confidence_levels() -> None:
    high = ParsedFields(
        order_id="1",
        field_provenance={"order_id": "body"},
    )
    assert compute_confidence(high, extraction_method="pymupdf", extraction_warnings=()) == "high"

    medium = ParsedFields(
        order_id="1",
        field_provenance={"order_id": "ocr"},
    )
    assert compute_confidence(medium, extraction_method="ocr", extraction_warnings=()) == "medium"

    low = ParsedFields(
        order_id="1",
        field_provenance={"order_id": "filename_fallback"},
    )
    assert compute_confidence(low, extraction_method="pymupdf", extraction_warnings=()) == "low"


def test_ocr_invoice_does_not_use_filename_for_order_id() -> None:
    parsed = parse_fields(
        doc_type="invoice",
        basename="batch1-1486.jpg",
        full_text="Seller: Example Corp\nTotal: 10.00\n",
        extraction_method="ocr",
    )
    assert parsed.order_id is None
    assert "order_id" not in parsed.field_provenance


def test_compute_confidence_period_filename_fallback_is_low() -> None:
    parsed = ParsedFields(
        period="2018-01",
        field_provenance={"period": "filename_fallback"},
    )
    assert compute_confidence(parsed, extraction_method="pymupdf", extraction_warnings=()) == "low"


def test_compute_confidence_with_extraction_warnings_is_low() -> None:
    parsed = ParsedFields(order_id="1", field_provenance={"order_id": "body"})
    assert (
        compute_confidence(parsed, extraction_method="pymupdf", extraction_warnings=("warn",))
        == "low"
    )


def test_compute_confidence_ocr_fallback_is_medium() -> None:
    parsed = ParsedFields(order_id="1", field_provenance={"order_id": "ocr"})
    assert (
        compute_confidence(parsed, extraction_method="ocr_fallback", extraction_warnings=())
        == "medium"
    )


def test_compute_confidence_without_key_fields_is_low() -> None:
    parsed = ParsedFields()
    assert compute_confidence(parsed, extraction_method="pymupdf", extraction_warnings=()) == "low"


def test_invoice_missing_optional_customer_name() -> None:
    parsed = parse_fields(
        doc_type="invoice",
        basename="invoice_1.pdf",
        full_text="Invoice\nOrder ID: 1\nCustomer ID: ABC\nTotalPrice\n10.0\n",
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "1"
    assert parsed.customer_id == "ABC"
    assert parsed.customer_name is None


def test_purchase_order_missing_order_date_and_customer_name() -> None:
    parsed = parse_fields(
        doc_type="purchase_order",
        basename="purchase_orders_9.pdf",
        full_text=(
            "Purchase Orders\nOrder ID\nOrder Date\n9\nPaul Henriot\nProducts\n"
            "Product ID:\nProduct:\nQuantity:\nUnit Price:\n1\nMilk\n2\n3.5\n"
        ),
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "9"
    assert parsed.order_date is None
    assert parsed.customer_name is None


def test_shipping_order_missing_optional_fields() -> None:
    parsed = parse_fields(
        doc_type="shipping_order",
        basename="order_9.pdf",
        full_text="Order ID: 9\n",
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "9"
    assert parsed.order_date is None
    assert parsed.customer_id is None
    assert parsed.customer_name is None


def test_inventory_period_from_filename_when_body_missing() -> None:
    parsed = parse_fields(
        doc_type="inventory_report",
        basename="StockReport_2017-01_1.pdf",
        full_text="Units in Stock\nUnit Price\nWidget\n1\n2\n3.0\n",
        extraction_method="pymupdf",
    )
    assert parsed.period == "2017-01"
    assert parsed.field_provenance["period"] == "filename_fallback"
    assert parsed.category is None


def test_inventory_missing_period_and_category() -> None:
    parsed = parse_fields(
        doc_type="inventory_report",
        basename="report.pdf",
        full_text="Units in Stock only\n",
        extraction_method="pymupdf",
    )
    assert parsed.period is None
    assert parsed.category is None
    assert parsed.line_items == []


def test_order_id_multiline_pattern() -> None:
    parsed = parse_fields(
        doc_type="shipping_order",
        basename="order_55.pdf",
        full_text="Order ID\n55\nTotal Price: 12.5\n",
        extraction_method="pymupdf",
    )
    assert parsed.order_id == "55"
    assert parsed.field_provenance["order_id"] == "body"


def test_parse_fields_ocr_fallback_provenance() -> None:
    parsed = parse_fields(
        doc_type="invoice",
        basename="invoice_2.pdf",
        full_text="Invoice\nOrder ID: 2\nTotalPrice\n5.0\n",
        extraction_method="ocr_fallback",
    )
    assert parsed.field_provenance["order_id"] == "ocr"
    assert parsed.field_provenance["total_amount"] == "ocr"


def test_purchase_order_line_items_skip_invalid_rows() -> None:
    text = """Products
Product ID:
Product:
Quantity:
Unit Price:
not-a-product-id
11
Queso
bad-qty
14.0
12
Milk
3
4.5
"""
    items = _parse_purchase_order_line_items(text)
    assert len(items) == 1
    assert items[0]["product_id"] == "12"
    assert items[0]["product_name"] == "Milk"


def test_purchase_order_line_items_without_products_section() -> None:
    assert _parse_purchase_order_line_items("No products here") == []


def test_inventory_line_items_without_marker() -> None:
    assert _parse_inventory_line_items("No unit price section") == []


def test_inventory_line_items_skip_invalid_rows() -> None:
    text = """Unit Price
Good Item
1
2
3.0
Widget A
x
y
z
"""
    items = _parse_inventory_line_items(text)
    assert len(items) == 1
    assert items[0]["product_name"] == "Good Item"


def test_inventory_line_items_stop_at_numeric_product_name() -> None:
    text = """Unit Price
1.5
1
2
3.0
Good Item
4
5
6.0
"""
    items = _parse_inventory_line_items(text)
    assert items == []


def test_invoice_with_customer_name() -> None:
    parsed = parse_fields(
        doc_type="invoice",
        basename="invoice_3.pdf",
        full_text="Invoice\nOrder ID: 3\nCustomer Name: Alice\nTotalPrice\n2.0\n",
        extraction_method="pymupdf",
    )
    assert parsed.customer_name == "Alice"
    assert parsed.field_provenance["customer_name"] == "body"


def test_purchase_order_with_order_date_and_customer_name() -> None:
    parsed = parse_fields(
        doc_type="purchase_order",
        basename="purchase_orders_10.pdf",
        full_text=(
            "Purchase Orders\nOrder ID: 10\nOrder Date: 2017-01-01\n"
            "Customer Name: Paul Henriot\nProducts\n"
            "Product ID:\nProduct:\nQuantity:\nUnit Price:\n1\nMilk\n2\n3.5\n"
        ),
        extraction_method="pymupdf",
    )
    assert parsed.order_date == "2017-01-01"
    assert parsed.customer_name == "Paul Henriot"
