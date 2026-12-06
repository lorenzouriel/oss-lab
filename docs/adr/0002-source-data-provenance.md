# ADR 0002 — Source data comes from rcd-corp, not from `data_gen/`

- **Status:** Accepted
- **Date:** 2026-12-06
- **Deciders:** Lorenzo
- **Supersedes / superseded by:** —
- **Related:** `docs/adr/0001-file-ingestion-commit-mechanism.md` (not yet written; due at the
  Phase 0 gate), `data_gen/README.md`, `PLAN.md § Wiring to rcd-corp`

## Context

Vendoring `data_gen/` (a reduced fork of rcd-corp's generator, 49 of its 55 tables) gave oss-lab the
*ability* to produce its own source landscape. That turned a previously settled fact — "source data
lives in rcd-corp" — into an open choice, and the two answers implied materially different compose
work:

| | A — consume rcd-corp | B — self-contained |
|---|---|---|
| Databases | join rcd-corp's network, read `rcd_postgres` / `rcd_sqlserver` / `rcd_mongodb` | oss-lab stands up its own 3 DB containers, filled by `data-gen --sink native` |
| Files | bind-mount `rcd-corp/output` read-only | `data-gen --sink parquet/csv/xlsx` writes oss-lab's own `output/` |
| rcd-corp must be up | yes, first | no |
| Container cost | +0 | +3, on a host where RAM is already the binding constraint |
| Main risk | the source landscape can shift under a run | the fork silently drifts from upstream |

The decision had to be made before EPIC-01 writes the compose files, because it determines what
`compose/docker-compose.core.yml` declares as `external` and whether the DuckDB ingestion container
needs a bind mount at all.

## Decision

**Option A. oss-lab consumes rcd-corp's running stack, and both couplings stay read-only.**

1. **Network** — all oss-lab services join rcd-corp's compose network `rcd-corp_default` as
   `external`, reaching `rcd_postgres:5432`, `rcd_sqlserver:1433`, `rcd_mongodb:27017`.
   rcd-corp must be up first.
2. **Files** — bind-mount `~/Workspace/Projects/labs/rcd-corp/output` **read-only** into the DuckDB
   ingestion container.

Source data is produced over there, not here:
`rcd-data generate --profile demo --seed 42 --sink native` (and `--sink parquet`).

### Rationale

- **RAM is the binding constraint, not convenience.** The spike measured ~7.3 GB genuinely free of
  30 GB, and the compose-profile split already exists because `gov` (OpenSearch) and `ai`
  (ClickHouse + pgvector) cannot both be up alongside Airflow. Option B spends 3 more containers to
  buy something option A already has for free.
- **Integration against a system we do not own is the point of the exercise.** A lakehouse whose
  sources it also generates has quietly removed the problem it exists to solve — including the
  "source landscape shifts under us" risk, which is a realistic hazard worth keeping rather than
  designing away.
- **One source of truth for the data.** Two generators that can both write the landscape is an
  invitation to debug a mismatch that is really a drift between them.

## Consequences

### What this does not change

`data_gen/` stays. Under option A it is **not** the production source of data, but it remains load
bearing in three ways, and these are now its stated purpose:

1. **`routing.py` is the scope contract.** It is what pins the 49 tables and their destinations, and
   `validate_routes()` is what fails loudly if a re-sync from upstream adds a table.
2. **`tests/test_referential_integrity.py` is the authoritative cross-store FK list** that silver
   must stitch — 48 assertions, all green, and the input to EPIC-04's `relationships` tests.
3. **Deterministic test fixtures.** The plan requires small committed fixture files for
   `tests/ingestion/test_file_loader.py` (a 3-row CSV, a tiny XLSX, two `.parquet` files).
   `data-gen` at `--seed 42` can produce those reproducibly, which is better than hand-carving them.

### Rules this creates

- **oss-lab's own `output/` is for fixtures and local experiments only. It is never the lake's
  input.** It is gitignored. The lake reads rcd-corp's `output/` through the read-only mount.
- **Do not mount rcd-corp's `output/` at a container path named `/output`.** Two directories called
  `output` — one ours, one theirs, one writable, one not — is a trap. Mount it at `/sources`
  (read-only) so the asymmetry is visible in every path in the ingestion code.
- **Never write into rcd-corp's databases**, with `--sink native` or anything else. That would
  mutate the source project, which the read-only file mount exists to prevent. The read-only
  constraint is about the whole project, not just its files.
- **`data_gen/` must not drift silently.** Re-sync it deliberately, and re-run
  `data-gen validate` plus `pytest data_gen/tests` after any re-sync. If the fork and rcd-corp ever
  disagree about the shape of a table, **rcd-corp wins** — it is what the pipeline actually reads.

### Costs accepted

- rcd-corp must be running before anything in oss-lab can ingest. Every ingestion story therefore
  has an external prerequisite, and `make` targets cannot bootstrap the sources themselves.
- The documented source-data hazards stay live rather than being engineered away: stale
  `stream_*.parquet` inflating row counts (cleanup is an rcd-corp operation,
  `rm -rf output/parquet/*/stream_*.parquet`), and `rcd_streamer` appending mid-run. Both are
  already handled — the bronze row-count test is `warn` for Parquet sources precisely so it
  discriminates this known artifact from a real bug.

## Revisit if

- rcd-corp becomes unavailable, or its schema starts changing faster than oss-lab can follow.
- CI needs to run tier-3 tests without a live rcd-corp. (Option B, scoped to CI only, would be the
  narrower answer there — not a wholesale switch.)
