"""Load processed artifacts and search index for MCP server (cap 4-5)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from procurement.index import KNOWLEDGE_DB_NAME, search_chunks
from procurement.model import ORDER_INDEX_METADATA_KEY

REQUIRED_PROCESSED_ARTIFACTS = (
    "documents.jsonl",
    "order_index.json",
    "catalog.json",
    "order_comparisons.json",
)

GAP_TYPES = frozenset(
    {
        "invoices_missing_po",
        "pos_missing_invoice",
        "orders_with_complete_set",
        "scanned_invoices_excluded_from_order_index",
    },
)


@dataclass
class KnowledgeStore:
    """In-memory view of processed artifacts and the FTS index."""

    documents: dict[str, dict]
    order_index: dict
    catalog: dict
    order_comparisons: dict
    index_path: Path

    @classmethod
    def load(cls, *, processed_dir: Path, index_dir: Path) -> KnowledgeStore:
        """Load all artifacts required by MCP tools."""
        missing = list(missing_artifacts(processed_dir=processed_dir, index_dir=index_dir))
        if missing:
            message = (
                "Processed artifacts missing. Run `make ingest` "
                "or `uv run python ingest.py` first.\n"
                + "\n".join(f"  - {path}" for path in missing)
            )
            raise FileNotFoundError(message)

        documents = load_documents_jsonl(processed_dir / "documents.jsonl")
        order_index = load_json(processed_dir / "order_index.json")
        catalog = load_json(processed_dir / "catalog.json")
        order_comparisons = load_json(processed_dir / "order_comparisons.json")
        return cls(
            documents=documents,
            order_index=order_index,
            catalog=catalog,
            order_comparisons=order_comparisons,
            index_path=index_dir / KNOWLEDGE_DB_NAME,
        )

    def get_document(self, doc_id: str) -> dict | None:
        """Return a document record by doc_id."""
        return self.documents.get(doc_id)

    def list_documents(
        self,
        *,
        doc_type: str | None = None,
        order_id: str | None = None,
        period: str | None = None,
    ) -> list[dict]:
        """List documents filtered by metadata."""
        if order_id:
            doc_ids = self.order_index.get(order_id)
            if not isinstance(doc_ids, list):
                return []
            records = [self.documents[doc_id] for doc_id in doc_ids if doc_id in self.documents]
        else:
            records = list(self.documents.values())

        if doc_type:
            records = [record for record in records if record.get("doc_type") == doc_type]
        if period:
            records = [record for record in records if record.get("period") == period]
        return sorted(records, key=lambda record: record["doc_id"])

    def search_documents(
        self,
        query: str,
        *,
        doc_type: str | None = None,
        order_id: str | None = None,
        period: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Search chunk text via FTS with optional metadata filters."""
        return search_chunks(
            self.index_path,
            query,
            doc_type=doc_type,
            order_id=order_id,
            period=period,
            limit=limit,
        )

    def get_comparison(self, order_id: str) -> dict | None:
        """Return a precomputed order comparison."""
        return self.order_comparisons.get(order_id)

    def get_gaps(self, gap_type: str) -> list[str]:
        """Return order or doc ids for a catalog gap list."""
        if gap_type not in GAP_TYPES:
            raise ValueError(f"Unknown gap_type: {gap_type}")
        values = self.catalog.get(gap_type, [])
        if gap_type == "scanned_invoices_excluded_from_order_index":
            return list(values)
        return list(values)

    def summary(self) -> dict:
        """Return corpus-level summary metadata for MCP tools."""
        metadata = self.catalog.get("ingest_metadata", {})
        inventory_reports = self.catalog.get("inventory_reports", [])
        return {
            "document_count": metadata.get("document_count", len(self.documents)),
            "document_counts": self.catalog.get("document_counts", {}),
            "order_count": len(
                [key for key in self.order_index if key != ORDER_INDEX_METADATA_KEY],
            ),
            "inventory_periods": sorted(
                {report.get("period") for report in inventory_reports if report.get("period")},
            ),
            "duplicate_basename_count": len(self.catalog.get("duplicate_basenames", {})),
            "generated_at": metadata.get("generated_at"),
            "invoices_missing_po_count": len(self.catalog.get("invoices_missing_po", [])),
        }


def missing_artifacts(*, processed_dir: Path, index_dir: Path) -> list[str]:
    """Return paths for required artifacts that are not present."""
    missing: list[str] = []
    for name in REQUIRED_PROCESSED_ARTIFACTS:
        path = processed_dir / name
        if not path.exists():
            missing.append(str(path))
    index_path = index_dir / KNOWLEDGE_DB_NAME
    if not index_path.exists():
        missing.append(str(index_path))
    return missing


def load_documents_jsonl(path: Path) -> dict[str, dict]:
    """Load documents.jsonl into a doc_id-keyed dict."""
    documents: dict[str, dict] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            documents[record["doc_id"]] = record
    return documents


def load_json(path: Path) -> dict:
    """Load a JSON object from disk."""
    return json.loads(path.read_text(encoding="utf-8"))


def truncate_document_text(record: dict, *, max_chars: int = 2000) -> dict:
    """Return a shallow copy of a document with truncated text fields."""
    copy = dict(record)
    full_text = str(copy.get("full_text") or "")
    if len(full_text) > max_chars:
        copy["full_text"] = f"{full_text[:max_chars]}..."
        copy["text_truncated"] = True
    else:
        copy["text_truncated"] = False

    pages = copy.get("pages") or []
    if pages:
        copy["pages"] = [
            {
                **page,
                "text": (
                    f"{page['text'][:max_chars]}..."
                    if len(str(page.get("text", ""))) > max_chars
                    else page.get("text", "")
                ),
            }
            for page in pages
        ]
    return copy
