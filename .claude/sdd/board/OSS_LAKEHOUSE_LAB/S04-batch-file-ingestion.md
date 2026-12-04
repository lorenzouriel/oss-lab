---
id: S04
feature: OSS_LAKEHOUSE_LAB
title: "Ingest flat files with DuckDB and commit with pyiceberg"
status: backlog
depends_on: [S03]
agent: airflow-specialist
files: [platform/2-batch/airflow/Dockerfile, libs/osslab/src/osslab/ingest/discover.py, libs/osslab/src/osslab/ingest/duck.py, libs/osslab/src/osslab/ingest/iceberg.py, libs/osslab/src/osslab/dags/files.py, libs/osslab/src/osslab/dags/assets.py, pipelines/files_parquet/pipeline.yml, pipelines/files_parquet/dag.py, tests/unit/test_discover.py]
updated: 2026-12-04
---

## Story 4: Ingest flat files with DuckDB and commit with pyiceberg (`libs/osslab/ingest/`, `pipelines/files_parquet/`)

**Description:** Delivers the batch plane end to end: the Airflow 3.x image, the two-stage
read/commit path of ADR-005, the Iceberg-resident offset table of ADR-006, and the
`files_parquet` pipeline that proves both. Satisfies AT-001, AT-009 and AT-014. Prerequisite
for Story 7 (Silver reads `bronze.web_sessions`) and Story 8 (the maintenance DAG reuses this
image). Manifest rows 24–27, 52–55, 58, 73–76, 100, 101, 108 (test deferred to S10).

**Actual Plan**

1. Create `platform/2-batch/airflow/Dockerfile` (row 24) from `apache/airflow:3.0.3-python3.11`;
   `COPY` and `pip install` `libs/osslab[lakehouse,ingest]` plus `requirements.txt`. Create
   `platform/2-batch/airflow/requirements.txt` (row 25) pinning `dbt-trino`,
   `dbt-core`, `duckdb`, `pyiceberg[pyarrow,s3fs]`, `pyarrow`, `trino[sqlalchemy]`.
   **Pin `dbt-trino==1.12.0` and treat the Trino 484 pairing as unverified** — dbt-trino is
   tested only up to Trino 478, so S07 must run `dbt parse`/`dbt build` against 484 early and
   loudly rather than discovering it at Gold.
2. Create `platform/2-batch/airflow/airflow.cfg` (row 26): `dags_folder=/opt/airflow/dags`,
   `executor=LocalExecutor`, `load_examples=False`, `parallelism=4`,
   `max_active_tasks_per_dag=4` (the 15 GB budget). Create
   `platform/2-batch/airflow/connections.yaml` (row 27) with **two** connections, `trino` and
   `seaweedfs` — not four. The manifest's `minio` becomes `seaweedfs` per ADR-012, and the
   `connect` and `flink-gateway` connections are dropped: ADR-007 keeps Airflow out of the
   realtime path and no M1 DAG imports those clients, so a connection for them would imply a
   coupling the architecture forbids. Mount the file and load it with
   `airflow connections import`. Add `airflow-init`, `airflow-apiserver`, `airflow-scheduler`
   to the `batch` profile in `compose.yaml`, plus a `postgres-airflow` metadata DB
   (**separate** from the source Postgres — never reuse the CDC-published database).
3. Create `libs/osslab/src/osslab/ingest/discover.py` (row 52). `discover(spec: PipelineSpec,
   table: str, catalog) -> list[FileRef]`: glob `spec.source.root / spec.source.path.format(
   table=table)` for `*.<fmt>`, read `bronze._ingest_state` filtered to
   `pipeline = spec.name`, and return only files whose `(source_path, file_mtime, file_size)`
   triple is absent — the triple, not the path alone, so a mid-tick partial write is re-read
   next run. `record_ingested(catalog, rows: list[IngestStateRow])` appends to
   `bronze._ingest_state` **only after** the data commit returns (step 5's ordering), so a
   crash re-ingests rather than skipping. This is the ADR-006 mechanism that makes AT-009 pass:
   `rcd-corp/docs/sources/parquet.md:34-35` documents that `generate` overwrites only
   `data.parquet` while `stream` adds a new `stream_<epoch_ms>.parquet` per tick
   (`rcd_data/sinks/parquet_sink.py:44,46`), so every previous session's stream files persist
   and keep being read. Re-running `generate` **changes `data.parquet`'s mtime and size**, so
   the triple correctly re-ingests it while leaving the stream files alone.
4. Create `libs/osslab/src/osslab/ingest/duck.py` (row 53) exactly as DESIGN Code Pattern 5
   specifies: an allow-listed `_READERS` dict (`parquet` → `read_parquet`, `csv` →
   `read_csv_auto`, `xlsx` → `st_read`), `INSTALL httpfs; LOAD httpfs;`, spatial loaded only
   for xlsx, and `.arrow()` out. Keep the `# noqa: S608` comment and the `ValueError` on an
   unknown format — the allow-list is what makes the f-string safe. Zero transformation: Bronze
   is raw (ADR-001). xlsx is exercised by unit tests here but its pipeline is M4 (AT-008).
5. Create `libs/osslab/src/osslab/ingest/iceberg.py` (row 54) with `append_to_bronze(...)`
   verbatim from DESIGN Code Pattern 5: three `append_column` lineage columns
   (`_ingested_at`, `_source_file`, `_source_system`), `table.append(enriched)`, and a
   3-attempt retry on `CommitFailedException` with `table.refresh()` between attempts.
   `retries=3` and the `_source_*` column names are fixed by the DESIGN; do not rename.
6. Create `libs/osslab/src/osslab/dags/assets.py` (row 55): `bronze_asset(table: str) ->
   Asset` returning `Asset(f"iceberg://bronze/{table}")` — the URI scheme is fixed by the
   DESIGN and S07 schedules on exactly these strings. Import from `airflow.sdk` (Airflow 3.x).
7. Create `libs/osslab/src/osslab/dags/files.py` (row 58): `build_file_dag(spec_dir: Path) ->
   DAG`. Load the spec, then emit one `@task` per table using dynamic task mapping, each with
   `outlets=[bronze_asset(t.name)]`, doing discover → `read_files` → `append_to_bronze` →
   `record_ingested` in that order. Tasks must be independent so one unreadable file fails only
   its own table (DESIGN Error Handling: "Fail the task, leave `_ingest_state` untouched").
   `retries=2`, `schedule=spec.schedule`, `catchup=False`, `max_active_runs=1`.
   Emit `rows_ingested_total` and `files_ingested_total` from `osslab.observability`.
8. Create `pipelines/files_parquet/pipeline.yml` (row 74) **verbatim from DESIGN Code
   Pattern 3** — six tables, `discovery: incremental`, `partition_by: ["days(_ingested_at)"]`,
   and `web_sessions` keyed on `session_id` (AT-014: the generic ingester must never assume
   `id`). The six parquet tables are confirmed against
   `../rcd-corp/rcd_data/routing.py:106-112`.
9. Create `pipelines/files_parquet/dag.py` (row 76) as the 3-line body of DESIGN Code
   Pattern 4 — nothing else belongs in a `dag.py`. Create
   `pipelines/files_parquet/schema.yml` (row 75) transcribed from
   `../rcd-corp/docs/sources/parquet.md`, including the two documented traps as column
   comments: `bounced` is derived (`pages_viewed == 1`) and `utm_campaign` (`camp_01`–`camp_49`)
   is **not** a `campaigns.id`. Create `pipelines/files_parquet/README.md` (row 73) and
   `pipelines/README.md` (row 66) covering pipeline anatomy, incremental discovery, and the
   stale-file hazard with the true reset command from `parquet.md:62`.
10. Mount `pipelines/` at `/opt/airflow/dags` and `${RCD_OUTPUT_DIR}` **read-only** into the
    Airflow containers — the batch plane reads source files and must never write them.
11. Create `tests/unit/test_discover.py` (row 100): a file absent from `_ingest_state` is
    returned; one present with the same triple is skipped; one present with a **changed mtime**
    is returned; `stream_*.parquet` files from a prior session are skipped while a rewritten
    `data.parquet` is returned (the AT-009 core); `record_ingested` is not called when the
    commit raises. Create `tests/unit/test_duck_readers.py` (row 101): parquet, csv and xlsx
    round-trip to Arrow with correct row counts; nulls survive; an unknown format raises
    `ValueError`. Both use a fake/in-memory state table — no containers.

**Architecture**

```text
files_parquet (@hourly)              pipeline.yml  (6 tables; web_sessions pk=session_id)
   │
   ├─ per table (dynamic task mapping, retries=2)
   │    discover.discover()  glob ∖ bronze._ingest_state on (path, mtime, size)
   │        │                      └─ stale stream_*.parquet SKIPPED      → AT-009
   │        ▼
   │    duck.read_files()    DuckDB read_parquet → Arrow        [reader only — ADR-005]
   │        ▼
   │    iceberg.append_to_bronze()  +_ingested_at +_source_file +_source_system
   │        │                        retry 3× on CommitFailedException
   │        ▼
   │    discover.record_ingested()   ← ONLY after the data commit succeeds
   │        ▼
   └──▶ outlets=[Asset("iceberg://bronze/<table>")] ──────────▶ S07 warehouse DAG
```

**Acceptance Criteria**

- [ ] `make batch` brings the Airflow scheduler and apiserver to `healthy`, with
      `airflow dags list` showing `files_parquet` and zero import errors
- [ ] `bronze.web_sessions` row count equals the source file's exactly after one run (AT-001)
- [ ] `bronze.web_sessions` is keyed on `session_id`; no code path assumes a column named `id`
      (AT-014)
- [ ] Re-running the DAG with no new files ingests **0 rows** and adds **0** rows to
      `_ingest_state`
- [ ] With `stream_*.parquet` files from a prior session present, a second run after
      `rcd-data generate` re-ingests only the rewritten `data.parquet` and never double-counts
      the stream files (AT-009)
- [ ] Killing the task between the data commit and `record_ingested` causes a re-ingest on the
      next run, never a silent skip — `_ingest_state` is written last
- [ ] `duck.read_files` raises `ValueError` for an unlisted format; the `_READERS` allow-list is
      the only interpolation source
- [ ] `append_to_bronze` adds exactly three lineage columns and performs no merge or overwrite
- [ ] Each table's task is independent: one corrupt file fails one task and the other five
      tables still commit
- [ ] The DAG emits `Asset("iceberg://bronze/<table>")` for all six tables, spelled exactly
- [ ] `pipelines/files_parquet/dag.py` is ≤5 lines and contains no business logic
- [ ] `connections.yaml` declares exactly `trino` and `seaweedfs` — no `connect`, no
      `flink-gateway` (ADR-007)
- [ ] `${RCD_OUTPUT_DIR}` is mounted read-only in every Airflow container
- [ ] `pytest tests/unit/test_discover.py tests/unit/test_duck_readers.py` passes with no
      container running
