"""Chunk documents for retrieval (cap 4)."""

from __future__ import annotations

import json
import re
from pathlib import Path

PAGE_CHUNK_DOC_TYPES = frozenset({"invoice", "purchase_order", "shipping_order", "contract"})
WHOLE_DOC_CHUNK_DOC_TYPES = frozenset({"inventory_report"})

CONTRACT_BOILERPLATE_PATTERNS = (
    re.compile(r"^Page \d+ sur \d+\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^TOTALENERGIES.*$", re.MULTILINE | re.IGNORECASE),
)


def build_chunks(records: list[dict]) -> list[dict]:
    """Build searchable text chunks from modeled document records."""
    chunks: list[dict] = []
    for record in records:
        chunks.extend(chunk_document(record))
    return chunks


def write_chunk_artifacts(*, chunks: list[dict], processed_dir: Path) -> None:
    """Write chunks.jsonl under processed_dir."""
    processed_dir.mkdir(parents=True, exist_ok=True)
    chunks_path = processed_dir / "chunks.jsonl"
    with chunks_path.open("w", encoding="utf-8") as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False) + "\n")


def chunk_document(record: dict) -> list[dict]:
    """Chunk a single document record according to doc_type rules."""
    doc_type = record["doc_type"]
    if doc_type in WHOLE_DOC_CHUNK_DOC_TYPES:
        return [_make_chunk(record=record, page=1, text=document_text(record))]
    if doc_type in PAGE_CHUNK_DOC_TYPES:
        return _page_chunks(record)
    return [_make_chunk(record=record, page=1, text=document_text(record))]


def _page_chunks(record: dict) -> list[dict]:
    pages = record.get("pages") or []
    if not pages:
        text = document_text(record)
        if record["doc_type"] == "contract":
            text = clean_contract_page_text(text)
        return [_make_chunk(record=record, page=1, text=text)]

    chunks: list[dict] = []
    for page_row in pages:
        page_number = int(page_row.get("page", 1))
        text = str(page_row.get("text", ""))
        if record["doc_type"] == "contract":
            text = clean_contract_page_text(text)
        chunks.append(_make_chunk(record=record, page=page_number, text=text))
    return chunks


def _make_chunk(*, record: dict, page: int, text: str) -> dict:
    doc_id = record["doc_id"]
    return {
        "chunk_id": f"{doc_id}__p{page}",
        "doc_id": doc_id,
        "source_path": record["source_path"],
        "doc_type": record["doc_type"],
        "page": page,
        "order_id": record.get("order_id"),
        "period": record.get("period"),
        "text": text.strip(),
    }


def document_text(record: dict) -> str:
    """Return full document text from record pages or full_text."""
    pages = record.get("pages") or []
    if pages:
        return "\n".join(str(page.get("text", "")) for page in pages)
    return str(record.get("full_text") or "")


def clean_contract_page_text(text: str) -> str:
    """Strip repeated contract header/footer boilerplate from page text."""
    cleaned = text
    for pattern in CONTRACT_BOILERPLATE_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()
