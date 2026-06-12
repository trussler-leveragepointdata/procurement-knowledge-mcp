# Capability Tracker

All seven capabilities are **Done** and implemented. Each row records options considered, the selected approach, and trade-offs (**gain** / **give up** / **mitigation**).

| # | Capability | Status | Options considered | Selected | Trade-offs accepted |
|---|------------|--------|-------------------|----------|---------------------|
| **1** | **Local data pipeline** | Done | **A:** Monolithic `ingest.py` · **B:** Staged pipeline (`discover` ? `extract` ? `index`) · **C:** Workflow orchestrator (Dagster/Prefect/Airflow) | **A+** — one entry point, light internal `procurement/` modules, fixed `processed/` + `index/` outputs, **discover registry** runs first | **Gain:** Fastest path to demo; one-command ingest; discover registry enforces unique `source_path` and `doc_id`, records basename collisions, prevents silent indexer overwrites. **Give up:** No per-stage re-run; no duplicate-**content** dedup. **Mitigation:** Fixed artifacts; README identity policy; data-flow diagram; skip `._*` / `.DS_Store`. |
| **2** | **Document parsing & extraction** | Done | **A:** PyMuPDF + Tesseract OCR fallback · **B:** Layout-aware parser · **C:** LLM/vision API extraction | **A** | **Gain:** Local, reproducible; OCR only for JPGs/empty PDFs. **Give up:** Flat text; OCR risk on scans; contract cites by page/snippet not section. **Mitigation:** `extraction_method`, page boundaries, excerpts for chunking/citations. |
| **3** | **Data modeling** | Done | **A:** Hybrid JSONL + order index · **B:** Normalized SQLite · **C:** Chunks + minimal metadata | **A (content-primary)** | **Gain:** Inspectable `documents.jsonl`; content-first fields; `order_index` / `catalog` for structured queries. **Give up:** Regex/OCR fragility; no clause-level contract model. **Mitigation:** `field_provenance`; filename fallback only with warnings; identity fields (`doc_id`, `basename`, `basename_collision`); `catalog.path_registry` + `duplicate_basenames`. |
| **4** | **Storage & retrieval** | Done | **A:** Vector primary · **B:** FTS5 only · **C:** Dual layer (structured + FTS5) | **C** | **Gain:** Structured reads for orders/gaps + FTS for evidence; no embeddings. **Give up:** No semantic paraphrase; FTS noise on OCR. **Mitigation:** `chunk_id = {doc_id}__p{page}`; upsert by `doc_id`; contract page chunks + header stripping. |
| **5** | **MCP server & tool design** | Done | **A:** Task-oriented suite · **B:** Minimal generic · **C:** Hyper-specific (10+ tools) | **A (refined)** — 3 generic + 2 granular audit (+ summary) | **Gain:** Granular tools where rubric scores high; generic search/list/get stay stable; thin MCP over precomputed artifacts. **Give up:** `order_comparisons.json` artifact; no hyper-specific per-question tools. **Mitigation:** Shared citation builder; `get_document` requires `doc_id`; citations use `doc_id` + `source_path`. |
| **6** | **Grounding & citations** | Done | **A:** Unified `sources[]` + shared citation builder · **B:** Prose-only / agent-formatted · **C:** MCP Resources as primary | **A** | **Gain:** Consistent structured citations on every tool; field/page/chunk granularity; provenance and confidence exposed. **Give up:** No MCP Resource URIs; contract cites by page/snippet; agent must follow citation instructions. **Mitigation:** `build_citation()`; deduped `sources`; `citation_label`; README grounding contract; low-confidence flags. |
| **7** | **Cross-document matching** | Done | **A:** Precomputed `order_comparisons.json` at ingest · **B:** Live join at MCP · **C:** Agent-driven comparison from text | **A** | **Gain:** Deterministic presence, total, and line-item rules; thin `compare_order_documents`; pairs with `catalog.json` for corpus gaps. **Give up:** No fuzzy/ML matching; PO total derived when missing; scanned JPGs excluded; refresh on re-ingest only. **Mitigation:** `product_id` first, name fallback; tolerance `0.01`; `overall_status` + `summary`; OCR flags in citations. |

---

## Cross-cutting policies

### Discover registry (cap 1)

| Step | Rule |
|------|------|
| Normalize path | Relative to `data/`, consistent separators |
| Skip non-documents | `._*`, `.DS_Store`, hidden files |
| Duplicate FQP | Same `source_path` in one run ? skip + warn (first wins) |
| `doc_id` | Path-derived slug — never basename alone |
| `doc_id` collision | Append `__{short_hash}` + warn |
| Basename tracking | ? `catalog.duplicate_basenames` |

**Out of scope:** duplicate **content** dedup (byte-identical files ingested separately unless added later).

### Content-primary field sourcing (cap 3)

| Priority | Source | Confidence | Linking? |
|----------|--------|------------|----------|
| 1 | Body text | High | Yes |
| 2 | OCR | Medium | Yes (with warnings) |
| 3 | Filename | Low | Only if 1–2 fail; flagged `filename_fallback` |

**From path only:** `source_path`, `doc_type` (folder), `doc_id` (path slug).

### Identity policy (caps 1, 3, 4, 5, 6)

| Concept | Rule |
|---------|------|
| `source_path` | One record per path; canonical citation anchor |
| `doc_id` | Unique index key; path-derived slug |
| `basename` | Informational only |
| `order_id` | Business link (content-derived); not file identity |
| Chunks / FTS | `chunk_id = {doc_id}__p{page}`; upsert by `doc_id` |

### Pipeline vs MCP

| Layer | Responsibility |
|-------|----------------|
| **Pipeline** | discover ? extract ? model ? compare ? chunk ? index |
| **MCP** | Thin reads over artifacts; `sources[]` on every tool; no PDF parsing at request time |

### Tool routing rubric (cap 5)

```
IF deterministic AND (domain_heavy OR high_failure_cost):
    ? granular tool + precomputed pipeline artifact
ELIF evidence retrieval or browse:
    ? generic tool (search / list / get)
ELSE:
    ? document in README only
```

---

## Artifacts

```
data/                          # raw source (read-only)

processed/
  documents.jsonl              # cap 2–3: records + identity + provenance
  order_index.json             # cap 3: order_id ? [doc_id] (body/OCR only)
  catalog.json                 # cap 3/7: gaps, inventory, path_registry, duplicate_basenames
  order_comparisons.json       # cap 7: per-order match results
  chunks.jsonl                 # cap 4: retrieval units

index/
  knowledge.db                 # cap 4: SQLite + FTS5

ingest.py                      # cap 1: discover ? extract ? model ? compare ? chunk ? index
mcp_server.py                  # cap 5–6: tools + citation builder
```

---

## MCP tools (cap 5)

| Type | Tool | Reads |
|------|------|-------|
| Generic | `search_documents` | `knowledge.db` |
| Generic | `list_documents` | `documents.jsonl`, `order_index.json` |
| Generic | `get_document` | `documents.jsonl` (`doc_id` required) |
| Granular audit | `find_document_gaps` | `catalog.json` |
| Granular audit | `compare_order_documents` | `order_comparisons.json` + citations from `documents.jsonl` |
| Summary | `get_knowledge_base_summary` | catalog / manifest |

---

## Citation schema (cap 6)

Every MCP tool returns a top-level `sources[]` array via shared `build_citation()`:

```json
{
  "doc_id": "invoices__invoice_10687",
  "source_path": "data/invoices/invoice_10687.pdf",
  "doc_type": "invoice",
  "page": 1,
  "chunk_id": null,
  "field": "total_amount",
  "value": 6201.9,
  "snippet": "TotalPrice 6201.9",
  "field_provenance": "body",
  "extraction_method": "pdf_text",
  "confidence": "high",
  "citation_label": "invoice_10687.pdf, page 1 — TotalPrice 6201.9"
}
```

**Agent grounding rules:** cite only from tool results; use `source_path` + page; disclose low confidence; never cite basename alone when `basename_collision: true`.

---

## Cross-document matching rules (cap 7)

| Rule | Detail |
|------|--------|
| Link key | Content-derived `order_id` |
| Presence | `invoice`, `purchase_order`, `shipping_order` in `order_index` |
| Totals | Compare within `0.01`; PO total derived from line items if missing |
| Line items | Match by `product_id`, else normalized `product_name` |
| Statuses | `complete_match`, `missing_purchase_order`, `missing_invoice`, `total_mismatch`, `line_item_mismatch`, etc. |
| Gaps vs compare | `catalog.json` = corpus-wide; `order_comparisons.json` = per-order |

---

## Assignment questions ? tools

| Question | Tool(s) |
|----------|---------|
| Invoices missing PO | `find_document_gaps` |
| PO supporting an invoice | `list_documents(order_id=...)` |
| Shipment vs invoice match | `compare_order_documents` |
| Contract terms (supply of goods) | `search_documents(doc_type=contract)` |
| Documents for order 10687 | `list_documents(order_id=10687)` |
| Mismatches across doc types | `compare_order_documents` / `find_document_gaps` |
| Inventory reports & periods | `list_documents(doc_type=inventory_report)` / `get_knowledge_base_summary` |
| Evidence for vendor/order/item | `search_documents` (+ filters) |

---

## Dev workflow additions (post-implementation)

Not separate capabilities; quality-of-life for development and validation:

| Item | Purpose |
|------|---------|
| `make test-fast` | Unit tests only; skips `@pytest.mark.integration` |
| `make check` | Lint + mypy + full suite with coverage |
| `make smoke` | `scripts/smoke_test_mcp.py` — all six tools against ingested artifacts |
| `scripts/run_mcp.sh` | Cursor MCP launcher (`uv` + `.env`) |
