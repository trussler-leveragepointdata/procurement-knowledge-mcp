#!/usr/bin/env python3
"""Smoke test MCP tools against ingested processed/ and index/ artifacts."""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import mcp_server  # noqa: E402
from procurement.store import KnowledgeStore

Check = tuple[str, Callable[[], None]]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _run_tool_checks(store: KnowledgeStore) -> list[Check]:
    def gaps_invoices_missing_po() -> None:
        payload = mcp_server.tool_find_document_gaps(store, "invoices_missing_po")
        _require("error" not in payload, str(payload.get("error")))
        _require(
            {"10436", "10687", "10839"} <= set(payload["ids"]),
            f"expected gap ids, got {payload['ids']}",
        )
        _require(bool(payload["sources"]), "expected citations in sources")

    def list_order_10687() -> None:
        payload = mcp_server.tool_list_documents(store, order_id="10687")
        doc_types = {doc["doc_type"] for doc in payload["documents"]}
        _require(
            doc_types >= {"invoice", "shipping_order"},
            f"expected invoice + shipping_order, got {doc_types}",
        )
        _require(payload["count"] == len(payload["sources"]), "sources count mismatch")

    def compare_order_10687() -> None:
        payload = mcp_server.tool_compare_order_documents(store, "10687")
        _require(payload["comparison"]["overall_status"] == "missing_purchase_order", payload)
        _require(
            any(source.get("field") == "total_amount" for source in payload["sources"]),
            "expected total_amount citation",
        )

    def search_contract_supply_goods() -> None:
        payload = mcp_server.tool_search_documents(
            store,
            "supply goods",
            doc_type="contract",
            limit=3,
        )
        _require(payload["count"] > 0, "expected contract hits")
        _require(payload["results"][0]["doc_type"] == "contract", payload["results"][0])
        _require(bool(payload["sources"][0].get("snippet")), "expected search snippet")

    def get_document_invoice_10687() -> None:
        payload = mcp_server.tool_get_document(store, "invoices__invoice_10687")
        _require(payload["document"]["doc_id"] == "invoices__invoice_10687", payload)
        _require(bool(payload["sources"]), "expected document citations")

    def knowledge_base_summary() -> None:
        payload = mcp_server.tool_get_knowledge_base_summary(store)
        _require(payload["summary"]["document_count"] == 45, payload["summary"])
        _require(payload["sources"] == [], "summary should not include sources")

    return [
        ("find_document_gaps(invoices_missing_po)", gaps_invoices_missing_po),
        ("list_documents(order_id=10687)", list_order_10687),
        ("compare_order_documents(10687)", compare_order_10687),
        ("search_documents(supply goods, contract)", search_contract_supply_goods),
        ("get_document(invoices__invoice_10687)", get_document_invoice_10687),
        ("get_knowledge_base_summary()", knowledge_base_summary),
    ]


def _protocol_checks() -> list[Check]:
    try:
        import mcp  # noqa: F401
    except ImportError:
        return []

    server = mcp_server.create_server()
    tool_calls: list[tuple[str, dict[str, Any]]] = [
        ("search_documents", {"query": "supply goods", "doc_type": "contract", "limit": 2}),
        ("list_documents", {"order_id": "10687"}),
        ("get_document", {"doc_id": "invoices__invoice_10687"}),
        ("find_document_gaps", {"gap_type": "invoices_missing_po"}),
        ("compare_order_documents", {"order_id": "10687"}),
        ("get_knowledge_base_summary", {}),
    ]

    async def check_tool(name: str, arguments: dict[str, Any]) -> None:
        result = await server.call_tool(name, arguments)
        payload = json.loads(result[0].text)
        _require("sources" in payload, f"{name}: missing sources in response")
        if name == "find_document_gaps":
            _require("10687" in payload.get("ids", []), f"{name}: 10687 not in gap ids")

    async def run_all() -> None:
        for name, arguments in tool_calls:
            await check_tool(name, arguments)

    def run_protocol() -> None:
        asyncio.run(run_all())

    return [(f"call_tool(all {len(tool_calls)} tools)", run_protocol)]


def main() -> int:
    print("MCP smoke test")
    print("--------------")

    try:
        mcp_server._check_artifacts()
        store = mcp_server._load_store()
    except FileNotFoundError as exc:
        print(f"FAIL  artifacts\n      {exc}")
        return 1

    checks = _run_tool_checks(store)
    protocol_checks = _protocol_checks()
    if protocol_checks:
        checks.extend(protocol_checks)
    else:
        print("SKIP  FastMCP protocol checks (mcp package not installed)")

    failed = 0
    for label, run in checks:
        try:
            run()
            print(f"PASS  {label}")
        except AssertionError as exc:
            failed += 1
            print(f"FAIL  {label}\n      {exc}")
        except Exception as exc:
            failed += 1
            print(f"FAIL  {label}\n      {type(exc).__name__}: {exc}")

    print("--------------")
    passed = len(checks) - failed
    print(f"{passed}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
