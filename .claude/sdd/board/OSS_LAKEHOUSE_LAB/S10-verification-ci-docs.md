---
id: S10
feature: OSS_LAKEHOUSE_LAB
title: "Prove the acceptance tests and document the lab"
status: backlog
depends_on: [S06, S07, S08, S09]
agent: test-generator
files: [tests/contracts/test_schema_matches_rcd_docs.py, tests/contracts/test_every_source_has_a_pipeline.py, tests/contracts/test_no_dag_in_streaming_pipelines.py, tests/integration/test_cdc_postgres.py, tests/integration/test_files_parquet.py, tests/integration/test_trino_federation.py, tests/e2e/test_spine.py, .github/workflows/ci.yml, README.md, docs/ARCHITECTURE.md]
updated: 2026-12-04
---

## Story 10: Prove the acceptance tests and document the lab (`tests/`, `.github/`, `docs/`)

**Description:** Converts the acceptance tests from prose into executable assertions, wires CI,
and writes the documentation that makes the lab legible to a reviewer in minutes. Lands last
because `test_spine.py` depends on every plane being up and the contract tests guard
cross-repo drift that only exists once the pipelines do. Covers the 14 of 16 acceptance tests
in M1 scope. Manifest rows 1, 9, 104–115.

**Actual Plan**

1. Create `tests/contracts/test_schema_matches_rcd_docs.py` (row 104, AT-010): parse the column
   tables out of `../rcd-corp/docs/sources/postgres.md` and `parquet.md` (markdown pipe tables
   under each `## \`<table>\`` heading — the shape is stable; fail loudly if the parse yields
   zero tables rather than passing vacuously), and compare against each
   `pipelines/*/schema.yml`. Compare **business columns only**, using
   `osslab.contracts.LINEAGE_COLUMNS` from Story 1 — never a locally redefined list. The
   failure message must name the offending column and both sides' values. Path to rcd-corp from
   `RCD_REPO_PATH`, skipping with a clear reason if the repo is absent.
2. Create `tests/contracts/test_every_source_has_a_pipeline.py` (row 105): import
   `rcd_data.routing` and assert every table in `TABLE_ROUTES` whose destination is in M1 scope
   (`POSTGRES`, `PARQUET`) appears in exactly one `pipelines/*/pipeline.yml`, mirroring
   rcd-corp's own `validate_routes` (`../rcd-corp/rcd_data/routing.py:159`). Exclude
   `LOADTEST_ONLY` (`routing.py:49`) — the `loadtest` profile is out of scope. Also assert
   every pipeline's declared PK matches the source docs, which is what catches
   `products: [sku]` and `web_sessions: [session_id]` — the two exceptions to the `id`
   convention, one of which the DEFINE does not record.
3. Create `tests/contracts/test_no_dag_in_streaming_pipelines.py` (row 106, AT-011): assert
   `0` files named `dag.py` exist under any `pipelines/cdc_*` or `pipelines/otel_*` directory,
   and — stronger, since it is the actual invariant — that no module under `pipelines/`
   imports `osslab.connect.client` or `osslab.flink.client`. Those clients exist for tests and
   init scripts only (ADR-007).
4. Create `tests/integration/test_cdc_postgres.py` (row 107) with four tests, `@pytest.mark.
   integration`, against a running `sources,lakehouse,streaming` stack:
   `test_insert_reaches_bronze` (AT-002, insert → `bronze.orders` within 60 s, polling not
   sleeping); `test_update_creates_second_version` (AT-003, drive one `advance_once` step
   directly rather than waiting on the mutator's 30 s tick, then assert ≥2 rows in
   `silver.scd_orders` with non-overlapping windows); `test_delete_removes_from_current_keeps_
   history` (AT-004); `test_restart_no_duplicate_pks` (AT-013, `docker kill` + restart Connect,
   assert no duplicate `id` in `bronze.orders`).
5. Create `tests/integration/test_files_parquet.py` (row 108) with three tests:
   `test_ingest_matches_source_count` (AT-001),
   `test_stale_stream_files_not_double_counted` (AT-009 — seed `stream_*.parquet` files from a
   "previous session", re-run `generate`, assert the count matches expectation or fails loudly,
   never silently double-counts), `test_web_sessions_keyed_on_session_id` (AT-014).
6. Create `tests/integration/test_trino_federation.py` (row 109, AT-006): a **single** Trino
   statement joining `iceberg.gold.mart_revenue_daily` to `postgres.public.customers` returns
   rows with no intermediate materialisation. Assert **correctness only** — the DEFINE's
   revised AT-006 states that Trino requires the joined tables to be in the same catalog for
   pushdown, so a cross-catalog join is *never* pushed down. Add no latency assertion; a
   performance assertion here would fail for a documented and accepted reason.
7. Create `tests/e2e/test_spine.py` (row 110) with two tests:
   `test_realtime_works_with_airflow_stopped` (AT-005 — the headline test: stop the Airflow
   scheduler and apiserver, insert into `public.orders`, assert the row still reaches
   `bronze.orders`, then assert the warehouse DAG has **not** advanced, proving plane
   separation in both directions) and `test_compaction_reduces_file_count` (AT-012).
8. Create `.github/workflows/ci.yml` (row 9) with container-free jobs only — the lab needs
   ~15 GB and will not run on a hosted runner: `ruff check`, `mypy`, `pytest tests/unit`,
   `pytest tests/contracts` (checking out rcd-corp alongside, so AT-010 guards drift in CI),
   `dbt deps && dbt parse` for `warehouse/`, and the AT-015 licence audit. Mark integration and
   e2e tests `-m "not integration and not e2e"` in CI and document that they are local-only.
9. Implement the AT-015 licence audit as a dedicated CI job with **two assertions**, per the
   DEFINE's revision: (a) **licence** — `pip-licenses` finds zero Confluent Community License,
   BSL or SSPL packages; (b) **supply chain** — every image tag in `compose.yaml` resolves to a
   pullable manifest from a maintained upstream (`docker manifest inspect` per tag). The two
   can diverge: MinIO passes (a) on AGPL-3.0 and fails (b), archived 2026-04-25 — which is why
   ADR-012 moved to SeaweedFS. Record the known-and-accepted exception verbatim: Flink's
   `avro-confluent` depends on `io.confluent:kafka-schema-registry-client`, which is
   **Apache-2.0**, so (a) passes but the lab must not claim "zero Confluent code"; the real trap
   is the Confluent **Protobuf and JSON Schema** converters, which the audit must reject by name.
10. Create `docs/ARCHITECTURE.md` (row 111), `docs/RUNBOOK.md` (row 112: start/stop per layer,
    the CDC prerequisites and why `02_replica_identity.sql` runs post-generate, generate-vs-
    capture including AT-016's documented failure mode and its recovery, and the
    `make reset-parquet` hazard reset), `docs/TEACHING.md` (row 113) and
    `docs/TOOL_EVALUATION.md` (row 114: the market-winner table plus rejected options,
    including the MinIO licence-passes/supply-chain-fails distinction, which is widely
    misreported and is a teaching asset in its own right).
11. Create `docs/decisions/` with **14** ADR files. Manifest row 115 now reads `001..014`
    (corrected from 9 in revision 1.3): 7 from Phase 0, 5 added in revision 1.2 (ADR-008…012)
    and 2 in revision 1.3 — **ADR-013** (CDC prerequisites as a boot sequence) and **ADR-014**
    (the mutator's one-step advance). Export each verbatim from the DESIGN's Key Decisions
    section as `001-bronze-append-only.md` … `014-mutator-single-step.md`.
12. Create `README.md` (row 1) last: what the lab is, the one-command-per-layer quickstart, the
    architecture diagram, and an honest "what is M1" scope statement naming AT-007 and AT-008
    as deferred to M2/M4. The architecture description must say **SeaweedFS**, never MinIO — the
    DESIGN's own diagram was corrected in revision 1.3, and `docs/TOOL_EVALUATION.md` carries
    the "why not MinIO" narrative as a teaching asset.

**Architecture**

```text
tests/
  unit/        (S01, S04, S06 — no containers)          ─┐
  contracts/   schema_matches_rcd_docs   → AT-010        │ CI: ruff · mypy · pytest -m
               every_source_has_a_pipeline               │     "not integration and not e2e"
               no_dag_in_streaming      → AT-011        │     dbt parse · licence audit
  integration/ cdc_postgres  → AT-002/003/004/013       │
               files_parquet → AT-001/009/014           │ local only
               trino_federation → AT-006 (correctness)  │ (needs ~15 GB)
  e2e/         test_spine   → AT-005 (Airflow stopped)  │
                            → AT-012 (compaction)      ─┘

licence audit = TWO assertions:  (a) no CCL/BSL/SSPL      (b) every image tag pullable
                                 MinIO: (a) PASS, (b) FAIL  → why ADR-012 exists
docs/decisions/  001..014  (14 ADRs — row 115, corrected in revision 1.3)
```

**Acceptance Criteria**

- [ ] 14 of 16 acceptance tests have an executing assertion; AT-007 and AT-008 are explicitly
      marked deferred to M2/M4 and AT-016 is documented as manual in `RUNBOOK.md`
- [ ] `test_schema_matches_rcd_docs.py` **fails with a non-zero exit naming the column** when a
      `schema.yml` column is renamed, and fails loudly if its markdown parse finds zero tables
- [ ] The contract test compares business columns only, importing
      `osslab.contracts.LINEAGE_COLUMNS` rather than redefining it
- [ ] `test_every_source_has_a_pipeline.py` asserts `products` is keyed on `sku` and
      `web_sessions` on `session_id`, and excludes the three `LOADTEST_ONLY` tables
- [ ] Adding a `dag.py` under `pipelines/cdc_postgres/` makes `test_no_dag_in_streaming_
      pipelines.py` fail (AT-011)
- [ ] With the Airflow scheduler and apiserver stopped, a row inserted into `public.orders`
      still reaches `bronze.orders`, **and** the warehouse DAG demonstrably does not advance
      (AT-005)
- [ ] Compaction halves the file count with an identical row count (AT-012)
- [ ] The federated query returns rows in a single statement, with **no** latency assertion
      (AT-006 asserts correctness, not pushdown)
- [ ] The licence audit runs both assertions and fails on a Confluent Community License
      package, on a BSL/SSPL package, and on an unpullable image tag — each independently
- [ ] CI is green and runs **no** container-based test; integration and e2e are excluded by
      marker and documented as local-only
- [ ] `docs/decisions/` contains **14** ADR files matching ADR-001…ADR-014
- [ ] `README.md` says SeaweedFS, never MinIO, in its architecture description
- [ ] `RUNBOOK.md` documents the generate-vs-capture failure mode and its recovery, and the
      `stream_*.parquet` reset
- [ ] `rcd-corp` is unmodified: `git -C ../rcd-corp status --porcelain` is empty after a full
      test run
