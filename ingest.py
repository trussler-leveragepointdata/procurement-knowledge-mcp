#!/usr/bin/env python3
"""Run the procurement knowledge base ingest pipeline.

Pipeline: discover -> extract -> model -> compare -> chunk -> index
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from pathlib import Path

from procurement.chunk import build_chunks, write_chunk_artifacts
from procurement.compare import build_comparisons, write_compare_artifacts
from procurement.discover import DiscoverEntry, discover_files
from procurement.extract import ExtractResult, extract_document
from procurement.index import build_search_index
from procurement.model import build_document_record, build_order_index, write_model_artifacts

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = PROJECT_ROOT / "processed"
INDEX_DIR = PROJECT_ROOT / "index"


def run_ingest(
    *,
    data_dir: Path = DATA_DIR,
    processed_dir: Path = PROCESSED_DIR,
    index_dir: Path = INDEX_DIR,
) -> None:
    """Execute the ingest pipeline."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    processed_dir.mkdir(parents=True, exist_ok=True)
    index_dir.mkdir(parents=True, exist_ok=True)

    discovery = discover_files(data_dir)
    print(f"Discovered {len(discovery.entries)} documents under {data_dir}")
    for doc_type, count in sorted(discovery.by_doc_type.items()):
        print(f"  {doc_type}: {count}")
    if discovery.duplicate_paths_skipped:
        print(f"  duplicate paths skipped: {len(discovery.duplicate_paths_skipped)}")
    if discovery.basename_index:
        print(f"  duplicate basenames: {len(discovery.basename_index)}")

    method_counts: dict[str, int] = defaultdict(int)
    warning_count = 0
    extracted_pairs: list[tuple[DiscoverEntry, ExtractResult]] = []
    for entry in discovery.entries:
        result = extract_document(entry.absolute_path)
        extracted_pairs.append((entry, result))
        method_counts[result.extraction_method] += 1
        warning_count += len(result.extraction_warnings)
        print(f"  extracted {entry.doc_id}: {result.extraction_method} ({result.char_count} chars)")

    print("Extraction summary:")
    for method, count in sorted(method_counts.items()):
        print(f"  {method}: {count}")
    if warning_count:
        print(f"  extraction warnings: {warning_count}")

    records = [build_document_record(entry, result) for entry, result in extracted_pairs]
    order_index = build_order_index(records)
    write_model_artifacts(records=records, order_index=order_index, processed_dir=processed_dir)
    order_count = len([key for key in order_index if not key.startswith("_")])
    print(f"  modeled {len(records)} documents -> {processed_dir / 'documents.jsonl'}")
    print(f"  order_index: {order_count} orders -> {processed_dir / 'order_index.json'}")

    catalog, order_comparisons = build_comparisons(
        records=records,
        order_index=order_index,
        discovery=discovery,
    )
    write_compare_artifacts(
        catalog=catalog,
        order_comparisons=order_comparisons,
        processed_dir=processed_dir,
    )
    comparisons_path = processed_dir / "order_comparisons.json"
    print(f"  compared {len(order_comparisons)} orders -> {comparisons_path}")
    print(f"  catalog gaps: {len(catalog['invoices_missing_po'])} invoices missing PO")

    chunks = build_chunks(records)
    write_chunk_artifacts(chunks=chunks, processed_dir=processed_dir)
    db_path = build_search_index(chunks=chunks, index_dir=index_dir)
    print(f"  chunked {len(chunks)} passages -> {processed_dir / 'chunks.jsonl'}")
    print(f"  indexed -> {db_path}")
    print(f"  processed: {processed_dir}")
    print(f"  index:     {index_dir}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingest procurement documents into processed/ and index/",
    )
    parser.add_argument("--data", type=Path, default=DATA_DIR, help="Raw data directory")
    parser.add_argument(
        "--processed",
        type=Path,
        default=PROCESSED_DIR,
        help="Output for JSONL artifacts",
    )
    parser.add_argument("--index", type=Path, default=INDEX_DIR, help="Output for search index")
    args = parser.parse_args(argv)

    try:
        run_ingest(data_dir=args.data, processed_dir=args.processed, index_dir=args.index)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
