# EPIC-02 — Bronze ingestion (Phase 2)

**Points:** 47 · **Depends on:** EPIC-01 · **Blocks:** EPIC-04

## Goal

Land all **49 tables** into `iceberg.bronze`, append-only with batch provenance, split by engine
strength: Trino's native connectors for the three databases, pandas for the three file formats.

Bronze for the databases is built as **dbt-trino models, not raw SQL** — that is what gives
OpenMetadata one unbroken lineage graph from source column to chart instead of a gap at bronze.

## Load semantics

Append-only, every run landing a full snapshot tagged with a new `_batch_id`. Bronze keeps everything;
silver decides what's authoritative. This is what makes `stream`-mode duplication tractable later.

---

### OSS-020 — dbt project init (dbt-trino)
**Points:** 3 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] `dbt debug` connects to Trino.
- [ ] `packages.yml` has `dbt_utils` + `dbt_expectations`; `dbt deps` succeeds.
- [ ] `dbt_project.yml` sets `+store_failures: true` with failures routed to the `dq` schema.
- [ ] Model paths split `bronze/`, `silver/`, `gold/`.

---

### OSS-021 — Bronze: Postgres (16 tables)
**Points:** 5 · **Depends on:** OSS-020, OSS-027

**Acceptance criteria**
- [ ] 16 models reading `postgres.public.*` → `iceberg.bronze.pg_*`.
- [ ] All provenance columns stamped.
- [ ] Row counts match the documented `demo` formulas (e.g. `orders` 10,000).

**Watch out**
- `products` is keyed on `sku`, not `id` (fact 4).
- `order_items` has **no timestamp of its own** — it inherits the parent order's time.

---

### OSS-022 — Bronze: SQL Server (9 tables)
**Points:** 3 · **Depends on:** OSS-020, OSS-027

**Acceptance criteria**
- [ ] 9 models reading `sqlserver.dbo.*` → `iceberg.bronze.mssql_*`.
- [ ] `attendance` lands 51,600 rows at `demo` (exact, at `--seed 42`; verified by a real run).

**Watch out**
- `attendance` is the densest table in the project and is **capped at 500 sampled employees** — at
  `standard` only 500 of 4,200 ever appear (fact 13). Not a bug.

---

### OSS-023 — Bronze: MongoDB (13 collections)
**Points:** 5 · **Depends on:** OSS-020, OSS-027

**Acceptance criteria**
- [ ] 13 models reading `mongodb.rcd_corp.*` → `iceberg.bronze.mongo_*`.
- [ ] Timestamps land as **strings** in bronze; casting is silver's job.
- [ ] `hashtags` preserved verbatim as a delimited string.

**Watch out**
- Dates are **ISO-8601 strings, not BSON dates** (fact 8). Lexicographic comparison works, arithmetic
  does not.
- `social_posts.hashtags` is a **comma-joined string, not an array** — it round-tripped through a
  DataFrame.
- Nothing is nested and there is no schema drift, so this is far simpler than a typical Mongo source.

---

### OSS-024 — Bronze: CSV via pandas (3 tables)
**Points:** 3 · **Depends on:** OSS-027, OSS-008

**Acceptance criteria**
- [ ] `fx_rates`, `training_records`, `recruitment_pipeline` → `iceberg.bronze.file_*`.
- [ ] Read with **`dtype=str, keep_default_na=False`** (the pandas spelling of `all_varchar`).
- [ ] `fx_rates` lands 5,760 rows at `demo`.

**Watch out**
- These files are **deliberately clean** — no injected dirt. Don't build a messiness-handling layer
  that has nothing to handle (fact 7).
- `fx_rates` has **no `id` column**; natural key is `(date, from_currency, to_currency)` (fact 4).
- `dtype=str` alone is not enough: without `keep_default_na=False` pandas turns empty strings into
  `NaN` and the all-varchar guarantee breaks silently (ADR 0001).

---

### OSS-025 — Bronze: XLSX via pandas (2 tables)
**Points:** 3 · **Depends on:** OSS-027, OSS-008

**Acceptance criteria**
- [ ] `budgets` (180 rows) and `social_ad_spend` → `iceberg.bronze.file_*`.
- [ ] Read via `pd.read_excel(..., dtype=str, keep_default_na=False)` (openpyxl engine).

**Watch out**
- **XLSX type-drift is the real hazard.** `stream` does a read-modify-rewrite, so `date` becomes
  `datetime64` and nullable ints become `float64`, and the drift *accumulates into the stored file*
  (fact 7). Reading as varchar makes bronze immune; silver casts.
- XLSX **silently truncates past 1,048,575 rows** — warning only, no failure.
- `budgets` has **no date column** at all; grain is `(year, quarter)` and `demo` is 2025 only (fact 13).

---

### OSS-026 — Bronze: Parquet via pandas (6 tables)
**Points:** 5 · **Depends on:** OSS-027, OSS-008

**Acceptance criteria**
- [ ] 6 event-stream tables → `iceberg.bronze.file_*`.
- [ ] A single glob read per table covering **both** `data.parquet` and `stream_*.parquet`.
- [ ] Hundreds of small input files land as compacted Iceberg data files.

**Watch out**
- **The small-file fix comes free**: `glob` the directory, one `pd.concat` of the frames, one Iceberg
  append. Don't write a separate compaction job for this.
- `generate` does **not** clear `output/parquet/`, so stale `stream_*.parquet` from old sessions inflate
  counts and cause genuine orphan-FK failures (fact 6). Cleanup is an `rcd-corp` operation:
  `rm -rf output/parquet/*/stream_*.parquet`.
- `shopping_cart_events.product_id` **holds a SKU** (fact 12). Leave it as-is in bronze; rename in silver.
- `web_sessions` is keyed on `session_id`, not `id` (fact 4).

---

### OSS-027 — Batch provenance + partitioning
**Points:** 3 · **Depends on:** OSS-020

The contract every bronze table obeys. Build this first — 021–026 all depend on it.

**Acceptance criteria**
- [ ] Every bronze table carries `_source_system`, `_source_format`, `_ingested_at`, `_batch_id`.
- [ ] `_batch_id` is constant within a run and unique across runs.
- [ ] Partitioned by `days(_ingested_at)`.
- [ ] One shared macro, not 49 copies.

**Watch out**
- Partitioning is pointless at `demo` volumes and included because it is the pattern worth learning.
  Keep it, but don't tune it.

---

### OSS-028 — Bronze row-count reconciliation test
**Points:** 3 · **Depends on:** OSS-021…026

**Acceptance criteria**
- [ ] Singular test compares bronze counts to the documented `demo` formulas.
- [ ] **`severity: warn` for Parquet-sourced tables**, `error` elsewhere.
- [ ] Failure message names the stale-file cleanup command.

**Watch out**
- Erroring on Parquet would train everyone to distrust a *correct* test, because stale `stream_*.parquet`
  inflates counts by design (fact 6). The test must discriminate a known artifact from an actual bug.
- `rcd_streamer` may be running and appending live. Stop it before trusting any count.

---

### OSS-029 — File-loader unit tests
**Points:** 3 · **Depends on:** OSS-024…026

**Acceptance criteria**
- [ ] Fixtures committed: a 3-row CSV, a tiny XLSX, and **two** Parquet files.
- [ ] Fixtures are **truncated slices of rcd-corp's real output**, not hand-written files.
- [ ] Asserts all-string typing applied, provenance columns stamped, `_batch_id` unique per run.
- [ ] Asserts the Parquet glob picks up both `data.parquet` **and** `stream_*.parquet`.
- [ ] Tier 1 — runs with no containers, and with rcd-corp absent.

**Watch out**
- Cut the fixtures from real output rather than authoring them. oss-lab keeps no generator of its own
  ([ADR 0002](../adr/0002-source-data-provenance.md)), and a hand-written file only proves the loader
  handles files you already imagined correctly.
- **Take the XLSX fixture from a workbook `stream` has already rewritten**, so it carries the real
  accumulated type drift (fact 7: `date` → `datetime64`, nullable int → `float64`). A clean XLSX
  exercises none of the hazard this test exists for.
- Once committed, these files are the test's ground truth — they must not be regenerated casually,
  or the test starts measuring a different thing than it did yesterday.

---

### OSS-030 — Declare file-bronze as dbt sources
**Points:** 2 · **Depends on:** OSS-024…026

File-bronze is written by pandas/PyIceberg, outside dbt, so it is the one break in the lineage graph.

**Acceptance criteria**
- [ ] `models/bronze/sources.yml` declares all 11 file-derived tables.
- [ ] Each of the 7 pseudo-FK trap columns is named with a comment saying it joins to nothing.
- [ ] Silver models `source()` these rather than hardcoding table names.

**Watch out**
- Trap columns to document and **never model** (fact 14): `stock_movements.reference_id`,
  `ab_test_exposures.session_id`, `web_sessions.utm_campaign`, `email_events.email`,
  `social_ad_spend.ad_set_id`, `rcd_card_transactions.card_id`, `expenses.department`.
