#!/usr/bin/env python3
"""Run the procurement knowledge base ingest pipeline.

Pipeline: discover -> extract -> model -> compare -> chunk -> index
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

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
    """Execute the full ingest pipeline (stubs until later steps are implemented)."""
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    processed_dir.mkdir(parents=True, exist_ok=True)
    index_dir.mkdir(parents=True, exist_ok=True)

    # TODO: step 2 - discover
    # TODO: step 3 - extract
    # TODO: step 4 - model
    # TODO: step 5 - compare
    # TODO: step 6 - chunk + index
    print("Ingest pipeline scaffold ready. Implement steps 2-6 to process documents.")
    print(f"  data:      {data_dir}")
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
