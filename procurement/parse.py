"""Regex field parsing with content-primary provenance (cap 3)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ORDER_ID_INLINE = re.compile(r"Order ID[:\s]+(\d+)", re.IGNORECASE)
ORDER_ID_MULTILINE = re.compile(r"Order ID\s*\n\s*(\d+)", re.IGNORECASE)
ORDER_ID_PO_HEADER = re.compile(
    r"Order ID\s*\nOrder Date\s*\nCustomer Name\s*\n(\d+)",
    re.IGNORECASE,
)
ORDER_DATE = re.compile(r"Order Date[:\s]+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
CUSTOMER_ID = re.compile(r"Customer ID[:\s]+(\S+)", re.IGNORECASE)
CUSTOMER_NAME = re.compile(r"Customer Name[:\s]+(.+)", re.IGNORECASE)
TOTAL_INLINE = re.compile(r"Total\s*Price[:\s]+([\d.]+)", re.IGNORECASE)
TOTAL_MULTILINE = re.compile(r"TotalPrice\s*\n\s*([\d.]+)", re.IGNORECASE)
PERIOD_BODY = re.compile(r"Stock Report for\s+(\d{4}-\d{2})", re.IGNORECASE)
CATEGORY_BODY = re.compile(r"Category\s*:\s*(.+?)(?:\s+id\s+category|$)", re.IGNORECASE | re.DOTALL)
INVOICE_LINE = re.compile(
    r"^(\d+)\s+(.+?)\s+(\d+)\s+([\d.]+)\s*$",
    re.MULTILINE,
)
SHIPPING_LINE = re.compile(
    r"Product:\s*(.+?)\s*\nQuantity:\s*(\d+)\s*\nUnit Price:\s*([\d.]+)",
    re.MULTILINE,
)
FILENAME_ORDER_ID = re.compile(
    r"(?:invoice_|order_|purchase_orders_)(\d+)",
    re.IGNORECASE,
)
FILENAME_PERIOD = re.compile(r"StockReport_(\d{4}-\d{2})", re.IGNORECASE)


@dataclass(frozen=True)
class ParsedFields:
    """Structured fields extracted from document text."""

    order_id: str | None = None
    order_date: str | None = None
    customer_id: str | None = None
    customer_name: str | None = None
    total_amount: float | None = None
    period: str | None = None
    category: str | None = None
    line_items: list[dict] = field(default_factory=list)
    field_provenance: dict[str, str] = field(default_factory=dict)
    parse_warnings: tuple[str, ...] = ()


def parse_fields(
    *,
    doc_type: str,
    basename: str,
    full_text: str,
    extraction_method: str,
) -> ParsedFields:
    """Parse business fields from extracted text using doc-type-specific rules."""
    parsers = {
        "invoice": _parse_invoice,
        "purchase_order": _parse_purchase_order,
        "shipping_order": _parse_shipping_order,
        "inventory_report": _parse_inventory_report,
        "contract": _parse_contract,
    }
    parser = parsers.get(doc_type)
    if parser is None:
        return ParsedFields(parse_warnings=(f"unknown_doc_type:{doc_type}",))
    return parser(basename=basename, full_text=full_text, extraction_method=extraction_method)


def compute_confidence(
    parsed: ParsedFields,
    *,
    extraction_method: str,
    extraction_warnings: tuple[str, ...],
) -> str:
    """Assign a simple document-level confidence score."""
    if extraction_warnings or parsed.parse_warnings:
        return "low"
    if parsed.order_id and parsed.field_provenance.get("order_id") == "filename_fallback":
        return "low"
    if parsed.period and parsed.field_provenance.get("period") == "filename_fallback":
        return "low"
    if not parsed.order_id and not parsed.period:
        return "low"
    if extraction_method in ("ocr", "ocr_fallback"):
        return "medium"
    return "high"


def _source_for_match(extraction_method: str, *, filename_fallback: bool = False) -> str:
    if filename_fallback:
        return "filename_fallback"
    if extraction_method in ("ocr", "ocr_fallback"):
        return "ocr"
    return "body"


def _set_field(
    provenance: dict[str, str],
    name: str,
    value: object,
    source: str,
) -> None:
    if value is not None and value != "" and value != []:
        provenance[name] = source


def _parse_order_id(
    full_text: str,
    basename: str,
    extraction_method: str,
    *,
    allow_filename_fallback: bool,
) -> tuple[str | None, dict[str, str]]:
    provenance: dict[str, str] = {}
    match = (
        ORDER_ID_INLINE.search(full_text)
        or ORDER_ID_PO_HEADER.search(full_text)
        or ORDER_ID_MULTILINE.search(full_text)
    )
    if match:
        order_id = match.group(1)
        _set_field(provenance, "order_id", order_id, _source_for_match(extraction_method))
        return order_id, provenance

    if allow_filename_fallback:
        filename_match = FILENAME_ORDER_ID.search(basename)
        if filename_match:
            order_id = filename_match.group(1)
            _set_field(
                provenance,
                "order_id",
                order_id,
                _source_for_match(extraction_method, filename_fallback=True),
            )
            return order_id, provenance

    return None, provenance


def _parse_total_amount(
    full_text: str,
    extraction_method: str,
) -> tuple[float | None, dict[str, str]]:
    provenance: dict[str, str] = {}
    match = TOTAL_INLINE.search(full_text) or TOTAL_MULTILINE.search(full_text)
    if not match:
        return None, provenance
    total = float(match.group(1))
    _set_field(provenance, "total_amount", total, _source_for_match(extraction_method))
    return total, provenance


def _parse_invoice(*, basename: str, full_text: str, extraction_method: str) -> ParsedFields:
    provenance: dict[str, str] = {}
    allow_filename = extraction_method != "ocr"
    order_id, order_prov = _parse_order_id(
        full_text,
        basename,
        extraction_method,
        allow_filename_fallback=allow_filename,
    )
    provenance.update(order_prov)

    if date_match := ORDER_DATE.search(full_text):
        order_date = date_match.group(1)
        provenance["order_date"] = _source_for_match(extraction_method)
    else:
        order_date = None

    if customer_id_match := CUSTOMER_ID.search(full_text):
        customer_id = customer_id_match.group(1)
        provenance["customer_id"] = _source_for_match(extraction_method)
    else:
        customer_id = None

    if customer_name_match := CUSTOMER_NAME.search(full_text):
        customer_name = customer_name_match.group(1).strip()
        provenance["customer_name"] = _source_for_match(extraction_method)
    else:
        customer_name = None

    total_amount, total_prov = _parse_total_amount(full_text, extraction_method)
    provenance.update(total_prov)

    line_items = _parse_invoice_line_items(full_text)
    if line_items:
        provenance["line_items"] = _source_for_match(extraction_method)

    return ParsedFields(
        order_id=order_id,
        order_date=order_date,
        customer_id=customer_id,
        customer_name=customer_name,
        total_amount=total_amount,
        line_items=line_items,
        field_provenance=provenance,
    )


def _parse_purchase_order(*, basename: str, full_text: str, extraction_method: str) -> ParsedFields:
    provenance: dict[str, str] = {}
    order_id, order_prov = _parse_order_id(
        full_text,
        basename,
        extraction_method,
        allow_filename_fallback=True,
    )
    provenance.update(order_prov)

    if date_match := ORDER_DATE.search(full_text):
        order_date = date_match.group(1)
        provenance["order_date"] = _source_for_match(extraction_method)
    else:
        order_date = None

    if customer_name_match := CUSTOMER_NAME.search(full_text):
        customer_name = customer_name_match.group(1).strip()
        provenance["customer_name"] = _source_for_match(extraction_method)
    else:
        customer_name = None

    line_items = _parse_purchase_order_line_items(full_text)
    if line_items:
        provenance["line_items"] = _source_for_match(extraction_method)

    total_amount, total_prov = _parse_total_amount(full_text, extraction_method)
    provenance.update(total_prov)

    return ParsedFields(
        order_id=order_id,
        order_date=order_date,
        customer_name=customer_name,
        total_amount=total_amount,
        line_items=line_items,
        field_provenance=provenance,
    )


def _parse_shipping_order(*, basename: str, full_text: str, extraction_method: str) -> ParsedFields:
    provenance: dict[str, str] = {}
    order_id, order_prov = _parse_order_id(
        full_text,
        basename,
        extraction_method,
        allow_filename_fallback=True,
    )
    provenance.update(order_prov)

    if date_match := ORDER_DATE.search(full_text):
        order_date = date_match.group(1)
        provenance["order_date"] = _source_for_match(extraction_method)
    else:
        order_date = None

    if customer_id_match := CUSTOMER_ID.search(full_text):
        customer_id = customer_id_match.group(1)
        provenance["customer_id"] = _source_for_match(extraction_method)
    else:
        customer_id = None

    if customer_name_match := CUSTOMER_NAME.search(full_text):
        customer_name = customer_name_match.group(1).strip()
        provenance["customer_name"] = _source_for_match(extraction_method)
    else:
        customer_name = None

    total_amount, total_prov = _parse_total_amount(full_text, extraction_method)
    provenance.update(total_prov)

    line_items = _parse_shipping_line_items(full_text)
    if line_items:
        provenance["line_items"] = _source_for_match(extraction_method)

    return ParsedFields(
        order_id=order_id,
        order_date=order_date,
        customer_id=customer_id,
        customer_name=customer_name,
        total_amount=total_amount,
        line_items=line_items,
        field_provenance=provenance,
    )


def _parse_inventory_report(
    *,
    basename: str,
    full_text: str,
    extraction_method: str,
) -> ParsedFields:
    provenance: dict[str, str] = {}
    if period_match := PERIOD_BODY.search(full_text):
        period = period_match.group(1)
        provenance["period"] = _source_for_match(extraction_method)
    elif period_match := FILENAME_PERIOD.search(basename):
        period = period_match.group(1)
        provenance["period"] = _source_for_match(extraction_method, filename_fallback=True)
    else:
        period = None

    if category_match := CATEGORY_BODY.search(full_text):
        category = re.sub(r"\s+", " ", category_match.group(1)).strip()
        provenance["category"] = _source_for_match(extraction_method)
    else:
        category = None

    line_items = _parse_inventory_line_items(full_text)
    if line_items:
        provenance["line_items"] = _source_for_match(extraction_method)

    return ParsedFields(
        period=period,
        category=category,
        line_items=line_items,
        field_provenance=provenance,
    )


def _parse_contract(*, basename: str, full_text: str, extraction_method: str) -> ParsedFields:
    del basename, full_text, extraction_method
    return ParsedFields()


def _parse_invoice_line_items(full_text: str) -> list[dict]:
    items: list[dict] = []
    for match in INVOICE_LINE.finditer(full_text):
        items.append(
            {
                "product_id": match.group(1),
                "product_name": match.group(2).strip(),
                "quantity": int(match.group(3)),
                "unit_price": float(match.group(4)),
            },
        )
    return items


def _parse_shipping_line_items(full_text: str) -> list[dict]:
    items: list[dict] = []
    for match in SHIPPING_LINE.finditer(full_text):
        items.append(
            {
                "product_id": None,
                "product_name": match.group(1).strip(),
                "quantity": int(match.group(2)),
                "unit_price": float(match.group(3)),
            },
        )
    return items


def _parse_purchase_order_line_items(full_text: str) -> list[dict]:
    section_match = re.search(r"Products\s*\n(.*)", full_text, re.DOTALL | re.IGNORECASE)
    if not section_match:
        return []
    section = section_match.group(1)
    lines = [line.strip() for line in section.splitlines() if line.strip()]
    if lines and lines[0].startswith("Product ID"):
        lines = lines[4:]

    items: list[dict] = []
    index = 0
    while index + 3 < len(lines):
        if not re.fullmatch(r"\d+", lines[index]):
            index += 1
            continue
        product_id = lines[index]
        product_name = lines[index + 1]
        try:
            quantity = int(lines[index + 2])
            unit_price = float(lines[index + 3])
        except ValueError:
            index += 1
            continue
        items.append(
            {
                "product_id": product_id,
                "product_name": product_name,
                "quantity": quantity,
                "unit_price": unit_price,
            },
        )
        index += 4
    return items


def _parse_inventory_line_items(full_text: str) -> list[dict]:
    marker = "Unit Price"
    start = full_text.find(marker)
    if start < 0:
        return []
    lines = [line.strip() for line in full_text[start + len(marker) :].splitlines() if line.strip()]

    items: list[dict] = []
    index = 0
    while index + 3 < len(lines):
        name = lines[index]
        if re.fullmatch(r"[\d.]+", name):
            break
        try:
            units_sold = int(lines[index + 1])
            units_in_stock = int(lines[index + 2])
            unit_price = float(lines[index + 3])
        except ValueError:
            index += 1
            continue
        items.append(
            {
                "product_id": None,
                "product_name": name,
                "quantity": units_sold,
                "unit_price": unit_price,
                "units_in_stock": units_in_stock,
            },
        )
        index += 4
    return items
