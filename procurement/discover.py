"""Discover registry: walk data/, assign doc_id, handle duplicate paths (cap 1)."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

FOLDER_TO_DOC_TYPE: dict[str, str] = {
    "invoices": "invoice",
    "purchase_orders": "purchase_order",
    "shipping_orders": "shipping_order",
    "inventory_reports": "inventory_report",
    "contracts": "contract",
}

ALLOWED_SUFFIXES = frozenset({".pdf", ".jpg", ".jpeg", ".png"})


@dataclass(frozen=True)
class DiscoverEntry:
    """A source file registered for ingest."""

    source_path: str
    doc_id: str
    doc_type: str
    basename: str
    absolute_path: Path
    basename_collision: bool = False
    ingest_warnings: tuple[str, ...] = ()


@dataclass
class DiscoverResult:
    """Outcome of scanning the data directory."""

    entries: list[DiscoverEntry] = field(default_factory=list)
    duplicate_paths_skipped: list[str] = field(default_factory=list)
    basename_index: dict[str, list[str]] = field(default_factory=dict)

    @property
    def by_doc_type(self) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for entry in self.entries:
            counts[entry.doc_type] += 1
        return dict(counts)


def is_discoverable_file(path: Path, relative_path: str) -> bool:
    """Return True when the file is under a known category folder with an allowed type."""
    if path.name.startswith("."):
        return False
    parts = Path(relative_path).parts
    if not parts or parts[0] not in FOLDER_TO_DOC_TYPE:
        return False
    return path.suffix.lower() in ALLOWED_SUFFIXES


def normalize_relative_path(path: Path, data_root: Path) -> str:
    """Return a stable POSIX path relative to data_root without a leading ./."""
    rel = path.relative_to(data_root).as_posix()
    return rel


def slugify(value: str) -> str:
    """Convert a path segment to a stable doc_id component."""
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_")


def make_doc_id(relative_path: str) -> str:
    """Build a doc_id from the full relative path (never basename alone)."""
    rel_path = Path(relative_path)
    folder = rel_path.parts[0] if len(rel_path.parts) > 1 else "root"
    stem = rel_path.stem
    return f"{slugify(folder)}__{slugify(stem)}"


def disambiguate_doc_id(doc_id: str, relative_path: str) -> str:
    """Append a short hash when two different paths would share a doc_id."""
    digest = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:6]
    return f"{doc_id}__{digest}"


def infer_doc_type(relative_path: str) -> str:
    """Infer document type from the top-level folder under data/."""
    folder = Path(relative_path).parts[0]
    doc_type = FOLDER_TO_DOC_TYPE.get(folder)
    if doc_type is None:
        raise ValueError(f"Unknown document folder for path: {relative_path}")
    return doc_type


def discover_files(data_dir: Path) -> DiscoverResult:
    """Walk data_dir, assign doc_ids, and enforce duplicate path rules."""
    data_dir = data_dir.resolve()
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Data directory not found: {data_dir}")

    result = DiscoverResult()
    seen_paths: dict[str, str] = {}
    seen_doc_ids: dict[str, str] = {}
    basename_to_doc_ids: dict[str, list[str]] = defaultdict(list)
    pending: list[DiscoverEntry] = []

    for path in sorted(data_dir.rglob("*")):
        if not path.is_file():
            continue

        relative_path = normalize_relative_path(path, data_dir)
        if not is_discoverable_file(path, relative_path):
            continue

        if relative_path in seen_paths:
            result.duplicate_paths_skipped.append(relative_path)
            continue
        seen_paths[relative_path] = relative_path

        doc_id = make_doc_id(relative_path)
        warnings: list[str] = []
        if doc_id in seen_doc_ids:
            original = seen_doc_ids[doc_id]
            doc_id = disambiguate_doc_id(doc_id, relative_path)
            warnings.append(
                f"doc_id_disambiguated:original={original};path={relative_path};doc_id={doc_id}",
            )
        seen_doc_ids[doc_id] = relative_path

        entry = DiscoverEntry(
            source_path=relative_path,
            doc_id=doc_id,
            doc_type=infer_doc_type(relative_path),
            basename=path.name,
            absolute_path=path,
            ingest_warnings=tuple(warnings),
        )
        pending.append(entry)
        basename_to_doc_ids[path.name].append(doc_id)

    duplicate_basenames = {name for name, ids in basename_to_doc_ids.items() if len(ids) > 1}
    for entry in pending:
        basename_collision = entry.basename in duplicate_basenames
        collision_warnings = list(entry.ingest_warnings)
        if basename_collision:
            others = [d for d in basename_to_doc_ids[entry.basename] if d != entry.doc_id]
            collision_warnings.append(
                f"duplicate_basename:also_at_doc_ids={','.join(others)}",
            )
        result.entries.append(
            DiscoverEntry(
                source_path=entry.source_path,
                doc_id=entry.doc_id,
                doc_type=entry.doc_type,
                basename=entry.basename,
                absolute_path=entry.absolute_path,
                basename_collision=basename_collision,
                ingest_warnings=tuple(collision_warnings),
            ),
        )

    result.basename_index = {name: ids for name, ids in basename_to_doc_ids.items() if len(ids) > 1}
    return result
