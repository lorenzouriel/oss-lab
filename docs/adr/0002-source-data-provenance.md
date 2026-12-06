# ADR 0002 — Source data comes from rcd-corp, not from `data_gen/`

- **Status:** Accepted (amended same day — see *Amendment* below)
- **Date:** 2026-12-06
- **Deciders:** Lorenzo
- **Supersedes / superseded by:** —
- **Related:** `docs/adr/0001-file-ingestion-commit-mechanism.md` (not yet written; due at the
  Phase 0 gate), `PLAN.md § Wiring to rcd-corp`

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

### Rules this creates

- **Do not mount rcd-corp's `output/` at a container path named `/output`.** Mount it at `/sources`,
  read-only. The path should say what it is — a set of sources this pipeline reads and never writes —
  so the asymmetry is visible in every path in the ingestion code.
- **Never write into rcd-corp's databases.** That would mutate the source project, which the
  read-only file mount exists to prevent. The read-only constraint is about the whole project, not
  just its files.
- **rcd-corp is the single source of truth for the source landscape.** oss-lab does not keep a second
  copy of the generator; see the amendment below.

## Amendment (2026-12-06, same day)

The decision above stands unchanged. Its original *Consequences* section kept the vendored
`data_gen/` fork on the grounds that it still had three jobs under option A (a scope contract, the
cross-store FK list, and fixture generation). **That was reconsidered and `data_gen/` was deleted**:
once oss-lab consumes rcd-corp, a second copy of the generator is a liability — it can drift from
the thing the pipeline actually reads, and the "rcd-corp wins on disagreement" rule it needed is a
sign the copy should not exist. One generator, in one place.

Its three jobs resolve to rcd-corp or to this plan instead:

| Job | Now served by |
|---|---|
| Scope contract (49 tables, 6 destinations) | `rcd-corp/rcd_data/routing.py`, mirrored in `PLAN.md` and enumerated in EPIC-02 |
| Cross-store FK list silver must stitch | `rcd-corp/rcd_data/tests/test_referential_integrity.py`, tabulated in `PLAN.md § Cross-store FKs` |
| Fixture files for `tests/ingestion/test_file_loader.py` | **truncated copies of rcd-corp's real output** — a 3-row slice of a real CSV is better evidence than a generated one |

What this costs: reading the source contract now means opening a sibling repo rather than this one,
and oss-lab cannot regenerate its sources if rcd-corp is unavailable. Both are accepted — they are
the same coupling option A already chose, made honest.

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
