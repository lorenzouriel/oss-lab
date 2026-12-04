# DESIGN: OSS Lakehouse Lab

> Technical design for implementing the OSS Lakehouse Lab — M1 (MVP) scope

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | OSS_LAKEHOUSE_LAB |
| **Date** | 2026-12-03 |
| **Author** | design-agent |
| **DEFINE** | [DEFINE_OSS_LAKEHOUSE_LAB.md](./DEFINE_OSS_LAKEHOUSE_LAB.md) |
| **Status** | Ready for Build |
| **Scope** | **M1 only.** M2–M5 reuse these patterns; each gets a design iteration via `/iterate` |
| **Design Confidence** | 0.92 weighted (was 0.88) — the five 0.70 slots (Trino/ClickHouse/MinIO/Nessie/Apicurio) are now source-verified via `/kb-build`; see Revision 1.2. Remaining gap is agent coverage, not knowledge. |

---

## Architecture Overview

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  DATA PLANE — always on, started by compose, runs with Airflow stopped       │
├──────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│   platform/0-sources                                                         │
│   ┌────────────────┐     ┌──────────────────┐                                │
│   │ Postgres 16    │◄────│ rcd-data stream  │ generate once → stream forever │
│   │ wal_level=     │     └──────────────────┘                                │
│   │   logical      │◄────┌──────────────────┐                                │
│   │ 16 tables      │     │ mutator service  │ UPDATE/DELETE via lifecycles   │
│   └───────┬────────┘     └──────────────────┘                                │
│           │ logical replication (pgoutput)                                   │
│   ┌───────▼─────────────────────┐                                            │
│   │ Debezium 3.x (Kafka Connect)│ unwrap SMT → flat rows + op,ts_ms,lsn      │
│   └───────┬─────────────────────┘                                            │
│           │                                                                  │
│   ┌───────▼──────────────────────────────┐   ┌──────────────────┐            │
│   │ Kafka 4.0 (KRaft)                    │◄──│ Apicurio Registry│ Avro       │
│   │ topic: rcd.public.<table>            │   └──────────────────┘            │
│   └───────┬──────────────────────────────┘                                   │
│           │ format: avro-confluent  (INSERT-ONLY stream — see ADR-004)       │
│   ┌───────▼──────────────────────────────┐                                   │
│   │ Flink 2.3 SQL — append only          │                                   │
│   └───────┬──────────────────────────────┘                                   │
└───────────┼──────────────────────────────────────────────────────────────────┘
            │
┌───────────▼──────────────────────────────────────────────────────────────────┐
│  LAKEHOUSE — Iceberg v2 on SeaweedFS, Nessie catalog                         │
├──────────────────────────────────────────────────────────────────────────────┤
│   bronze.*   APPEND-ONLY change log   partition: days(_ingested_at)          │
│      + _ingested_at, _source_system, _cdc_op, _cdc_ts_ms, _cdc_lsn           │
│                   │                                                          │
│                   │  dbt-trino                                               │
│         ┌─────────┴──────────┐                                               │
│         ▼                    ▼                                               │
│   silver.stg_*         silver.scd_*        ← both derived from the SAME log   │
│   (current state:      (SCD2 history:         ADR-002 / ADR-003              │
│    dedupe by lsn)       window over log)                                     │
│         └─────────┬──────────┘                                               │
│                   ▼                                                          │
│   silver.core  dim_customer · fct_orders   partition: days(date)             │
│                   ▼                                                          │
│   gold.*       mart_revenue_daily                                            │
└───────────┬──────────────────────────────────────────────────────────────────┘
            │
┌───────────┼──────────────────────────────────────────────────────────────────┐
│  CONTROL PLANE — scheduled only. Never in the realtime path.                 │
├───────────┼──────────────────────────────────────────────────────────────────┤
│   ┌───────▼───────────┐   ┌──────────────────┐   ┌───────────────────────┐   │
│   │ Airflow 3.x       │   │ DuckDB           │   │ Prometheus            │   │
│   │ files_parquet DAG │──▶│ read flat files  │   │ connector/lag/        │   │
│   │ warehouse DAG     │   │ → pyiceberg      │   │ checkpoint alerts     │   │
│   │ maintenance DAG   │   └──────────────────┘   └───────────────────────┘   │
│   └───────────────────┘                                                      │
└──────────────────────────────────────────────────────────────────────────────┘
            │
┌───────────▼──────────────────────────────────────────────────────────────────┐
│  SERVING                                                                     │
│   Trino  ──┬── iceberg (bronze/silver/gold)                                  │
│            └── postgres, sqlserver, mongodb  ← live federation               │
│      ▼                                                                       │
│   Superset (BI marts)                                                        │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Components

| Component | Purpose | Technology |
|-----------|---------|------------|
| Source databases | Hold rcd-corp data with CDC enabled at first boot | Postgres 16-alpine (`wal_level=logical`) |
| Generator | Populate sources once, then stream appends forever | rcd-data (pip-installed from `../rcd-corp`) |
| **Mutator** | Issue `UPDATE`/`DELETE` so CDC emits `u`/`d` — without which SCD2 is untestable | Python + `rcd_data.utils.state_machines` |
| CDC capture | Turn WAL into flat change events with `op`, `ts_ms`, `lsn` | Debezium 3.x on Kafka Connect |
| Event bus | Durable, replayable change log | Apache Kafka 4.0 (KRaft, no ZooKeeper) |
| Schema registry | Avro schemas; OSI-licensed, unlike Confluent SR | Apicurio Registry (Apache 2.0) |
| Stream processing | Append change events into Bronze, add lineage columns | Flink **2.3** SQL + `iceberg-flink-runtime-2.3-1.12.0` (2.0/2.1 are EOL for Iceberg — ADR-009) |
| Object store | S3-compatible warehouse storage | **SeaweedFS** (Apache-2.0) — replaced MinIO, ADR-012 |
| Table format | ACID, time travel, multi-engine reads | Iceberg **v2** (v3 is experimental in Trino — ADR-008) |
| Catalog | Iceberg REST endpoint + branching for later WAP | Nessie |
| Batch ingestion | Read flat/XLSX files Trino cannot; commit via pyiceberg | DuckDB + pyiceberg, in Airflow |
| Orchestration | File ingestion, dbt, Iceberg maintenance — **not** streaming | Airflow 3.x (asset-aware) |
| Transformation | Bronze → Silver → Gold | dbt-trino |
| Query engine | Lakehouse SQL + live-source federation | Trino |
| BI | Dashboards over Gold | Apache Superset |
| Streaming observability | Liveness, consumer lag, checkpoint age | Prometheus + Grafana |

---

## Key Decisions

### Decision 1: Bronze is append-only; nothing upserts into it

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.95 — KB `medallion/concepts/bronze-layer.md` |

**Context:** The obvious Flink→Iceberg CDC pattern uses `'write.upsert.enabled' = 'true'` (KB `streaming/patterns/cdc-patterns.md`), which collapses each key to its current state. The DEFINE's success criteria require SCD2 with ≥2 versions per row (AT-003) and delete history retained after a tombstone (AT-004).

**Choice:** Bronze tables are `append`-only Iceberg tables holding the **raw change log** — every `c`, `u` and `d` event as its own row, plus lineage columns. No MERGE, no upsert, no overwrite in Bronze.

**Rationale:** KB `medallion/concepts/bronze-layer.md` (confidence 0.95) states it flatly: *"Write mode: `append` — Never overwrite or merge in Bronze"* and *"preserving every version of every record for auditability and reprocessing."* An upserted Bronze would make AT-003 and AT-004 impossible to satisfy, because the history they assert would already have been discarded at ingestion. Keeping the full log also makes Silver reproducible: it can be dropped and rebuilt from Bronze at any time.

**Alternatives Rejected:**
1. **Upsert into Bronze** (the KB CDC snippet's default) — rejected: destroys the history that two acceptance tests assert, and violates the Bronze contract at 0.95 confidence.
2. **Two Bronze tables per source** (one append log + one upserted current view) — rejected: doubles storage and write paths for something Silver computes in one SQL statement.

**Consequences:**
- Bronze grows monotonically; `expire_snapshots` manages snapshot metadata, not rows. Accepted — row volume is bounded by the lab's profiles.
- Every Silver model must deduplicate. Centralised in one macro (`cdc_latest`) rather than repeated.
- Querying "current state" directly from Bronze is wrong by construction, which is a useful thing to teach.

---

### Decision 2: SCD2 is computed by window function over the CDC log, not by `dbt snapshot`

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.90 |

**Context:** The DEFINE's planned structure listed `warehouse/snapshots/scd_{customers,orders,tickets}.sql`, and KB `dbt/patterns/snapshot-scd2.md` is the house pattern for SCD2.

**Choice:** Do not use `dbt snapshot`. Derive SCD2 in a dbt model using `LEAD(_cdc_ts_ms) OVER (PARTITION BY id ORDER BY _cdc_lsn)` over the Bronze change log to close each validity window. **This supersedes the DEFINE's `snapshots/` plan.**

**Rationale:** `dbt snapshot` samples a source's *current* state on each run and diffs it. That is correct when the source is a mutable table polled periodically — the case the KB pattern is written for. Here we already hold the complete change log, and dbt runs on an asset trigger rather than per-change. If the mutator advances an order `paid → picked → shipped` between two dbt runs, a snapshot records only `shipped` and **silently loses two versions**. A window function over the log reconstructs every version, is idempotent, and can be rebuilt from scratch. The KB pattern is not wrong; its precondition (mutable source, no change log) does not hold.

**Alternatives Rejected:**
1. **`dbt snapshot` with `strategy='timestamp'`** — rejected: loses intra-interval versions, and `rcd-corp` tables have no `updated_at` column for it to key on (verified against `docs/sources/postgres.md`).
2. **`dbt snapshot` with `strategy='check'`** on `status` — rejected: same sampling loss, plus a full table scan per run.
3. **Flink-side SCD2** — rejected: puts business modelling in the ingestion layer and makes it untestable without a cluster.

**Consequences:**
- `warehouse/snapshots/` does not exist; `dbt snapshot` is never run. Documented in `docs/decisions/`.
- AT-003's reference to `snapshots.scd_orders` becomes `silver.scd_orders`. Behaviour asserted is unchanged.
- SCD2 correctness is testable in pure SQL with no dbt state, which `assert_scd2_no_overlap` exploits.

---

### Decision 3: The CDC watermark is Debezium metadata, not a source column

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.90 |

**Context:** Ordering change events requires a monotonic key. `rcd-corp`'s tables carry `created_at` and `date` but **no `updated_at`** — confirmed in `docs/sources/postgres.md`. The mutator will change `status` in place, leaving no source-side trace of when.

**Choice:** Carry `op`, `source.ts_ms` and `source.lsn` from Debezium into Bronze as `_cdc_op`, `_cdc_ts_ms`, `_cdc_lsn`. Order by `_cdc_lsn` (strictly monotonic per Postgres instance); use `_cdc_ts_ms` for freshness SLAs and SCD2 window bounds.

**Rationale:** LSN is the database's own total order, immune to clock skew and to two updates landing in the same millisecond — which a 30-second mutator tick makes likely. Adding an `updated_at` column to the sources was the alternative, but it means DDL against data a third-party generator owns and would diverge from what `docs/sources/` documents, breaking the AT-010 contract test.

**Alternatives Rejected:**
1. **Add `updated_at` to source tables** — rejected: DDL drift against rcd-corp's documented schema; breaks the contract test that guards it.
2. **Order by `_cdc_ts_ms` alone** — rejected: millisecond collisions under batch mutation produce non-deterministic SCD2 ordering.
3. **Kafka offset as the order key** — rejected: per-partition only, so it gives no total order across a multi-partition topic.

**Consequences:**
- Bronze schemas differ from source schemas by five lineage columns. The contract test compares only business columns.
- Silver's dedupe and SCD2 both key on `_cdc_lsn`, so Postgres and SQL Server need separate (but analogous) watermark expressions in M2.
- **The sources carry no primary keys at all.** `rcd-corp/docs/sources/postgres.md:32`, verbatim: *"No indexes, primary keys or foreign keys are created — `to_sql` doesn't emit them."* Two consequences follow, both handled in ADR-013: Postgres **rejects** `UPDATE`/`DELETE` on a published table until `REPLICA IDENTITY FULL` is set, and Debezium has no PK metadata, so it emits **null-keyed** records unless `message.key.columns` is declared.

---

### Decision 4: Unwrap at the connector; Flink reads an insert-only stream

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.85 |

**Context:** Flink can read Debezium envelopes natively via `format = 'debezium-avro-confluent'`, which produces a **changelog** stream (`+I`/`-U`/`+U`/`-D`). Writing a changelog stream into an append-only Iceberg table is not a clean operation — Flink wants an upsert sink for it, which ADR-001 forbids.

**Choice:** Apply Debezium's `ExtractNewRecordState` SMT at the connector with `delete.handling.mode=rewrite`, `drop.tombstones=true` and `add.fields=op,source.ts_ms,source.lsn`. Flink then reads the topic as plain `format = 'avro-confluent'` — an insert-only stream of flat rows — and appends.

**Rationale:** This keeps the ingestion job a trivial `INSERT INTO bronze SELECT ... FROM kafka_source`, with no changelog-to-append conversion and no upsert sink. `delete.handling.mode=rewrite` turns a delete into an ordinary row carrying `__deleted=true`, so deletes survive as data rather than as an absence — which is exactly what AT-004 needs.

**Alternatives Rejected:**
1. **`debezium-avro-confluent` format in Flink** — rejected: yields a changelog requiring an upsert sink, contradicting ADR-001.
2. **`drop.tombstones=false`** (the KB snippet's value) — rejected: null-valued tombstone records cannot be deserialized by an append-only Avro reader and would fail the job. We diverge from the KB example deliberately, because that example pairs with an upsert sink and we do not.

**Consequences:**
- A deleted row appears in Bronze with `__deleted=true` and its before-image columns; Silver filters it from current state while SCD2 keeps it as a closing version.
- Schema history still needs its own internal topic; connector config must declare it.

---

### Decision 5: DuckDB reads, pyiceberg commits

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.85 |

**Context:** DuckDB is the batch engine (Phase 0), but KB `modern-stack/concepts/duckdb.md` flags its Iceberg **write** support as *"improving but still maturing"* and notes *"concurrent write access is restricted"*. `modern-stack/patterns/duckdb-patterns.md` shows only `iceberg_scan()` — a reader.

**Choice:** DuckDB reads source files and normalises to an Arrow table; **pyiceberg** performs the Iceberg commit against the Nessie REST catalog. Neither Trino nor dbt writes Bronze.

**Rationale:** It uses each tool where it is strong — DuckDB for reading messy formats (it is the only component that can read XLSX at all), pyiceberg for a transactional catalog-aware commit — and avoids depending on a maturing write path for the layer everything else is derived from. Arrow hands off zero-copy between them.

**Alternatives Rejected:**
1. **DuckDB writes Iceberg directly** — rejected on the KB's own maturity warning; revisit when the extension stabilises (tracked as A-003/A-012).
2. **Trino `INSERT` for file Bronze** — rejected: Trino cannot read XLSX, so two code paths would be needed for one layer.

**Consequences:**
- `osslab.ingest` has a two-stage shape (`duck.py` reads → `iceberg.py` commits) that build must preserve.
- pyiceberg commit conflicts need retry handling; centralised in `iceberg.py`.

---

### Decision 6: File ingestion offsets live in Iceberg, not on local disk

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.80 |

**Context:** `rcd-corp/docs/sources/parquet.md` documents a hazard upstream calls *"the single most common source of confusing row counts in the project"*: `generate` overwrites only `data.parquet`, so every `stream_*.parquet` from previous sessions survives and keeps being read. The DEFINE captures it as a constraint and AT-009.

**Choice:** Track ingested files in an Iceberg side table `bronze._ingest_state(pipeline, source_path, file_mtime, file_size, rows, ingested_at)`. Discovery diffs the directory listing against it and ingests only unseen `(path, mtime, size)` triples. `_source_file` is also stamped on every Bronze row.

**Rationale:** Putting offset state in the lakehouse makes it survive container restarts, be queryable when counts look wrong (which the upstream doc says they will), and be inspectable by the same SQL as the data — all useful for teaching. A local state file inside an ephemeral Airflow container would lose exactly the information needed to debug the hazard.

**Alternatives Rejected:**
1. **Local JSON/SQLite state file** — rejected: dies with the container, invisible to SQL.
2. **Trust `data.parquet` + glob all `stream_*`** — rejected: double-counts on re-`generate`, the precise failure AT-009 guards.
3. **Airflow XCom / Variables** — rejected: couples data state to orchestrator state, and streaming pipelines have no DAG to hold it.

**Consequences:**
- `files_parquet` is idempotent and safely re-runnable.
- One extra Iceberg table outside the medallion layers; named with a leading underscore to mark it as operational.

---

### Decision 7: Streaming is activated by one-shot init containers

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |
| **Confidence** | 0.80 |

**Context:** Phase 0 established that Airflow must not sit in the realtime path (AT-005). Something must still register connectors and submit Flink jobs.

**Choice:** `connect-init` POSTs every `pipelines/*/connector.json` to the Connect REST API and exits; `flink-init` submits every `pipelines/*/flink/*.sql` via the SQL Gateway and exits. Both are idempotent, `depends_on` service health, and are part of the `streaming` compose profile. Liveness afterwards belongs to Prometheus.

**Rationale:** Registration is a startup fact, not a schedule. `PUT /connectors/{name}/config` is idempotent, so re-running the init container converges rather than erroring. Flink's own restart strategy and checkpoint recovery handle job failure far better than an external re-submit, which would fight that recovery.

**Alternatives Rejected:**
1. **Airflow supervisor DAG** — rejected in Phase 0: hourly polling is strictly worse than continuous alerting and competes with Flink's recovery.
2. **Manual `curl` in the README** — rejected: breaks the one-command success criterion.

**Consequences:**
- Compose encodes ordering via health gates; a slow Kafka start must not race the init.
- `osslab.connect.client` and `osslab.flink.client` remain in the package for tests, though no DAG imports them.

---

### Decision 8: Iceberg format version 2, not v3

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |

**Context:** Phase 0 and the DEFINE both specified Iceberg **v3**, carried over from the KB's
format comparison. `/kb-build` research against the **Trino 484** Iceberg connector docs found,
verbatim: *"The connector supports Apache Iceberg table spec versions 1 and 2. **Support for
format version 3 is experimental.**"* The `format_version` table property defaults to **2**, and
`add_files`/`add_files_from_table` are **not supported** on v3. Flink's and pyiceberg's v3 *write*
support could not be verified at all.

**Choice:** Standardise on **Iceberg format version 2**.

**Rationale:** This lab has **three independent writers** (Flink, pyiceberg, Trino/dbt) against
the same tables. v3 would put all three on a path that one engine calls experimental and the
other two have unverified support for. A-013 makes teaching correctness the tie-breaker when the
lab's four purposes conflict, and a reference architecture that demonstrates an experimental
format interop path teaches the wrong lesson.

**Alternatives Rejected:**
1. **Keep v3** — rejected: experimental in the one engine that does maintenance and transforms,
   with two unverified writers. Revisit when Trino declares it stable.
2. **v3 for Bronze only** — rejected: mixed format versions across layers adds a teaching
   liability for no gain, and Bronze is where `add_files` would matter most.

**Consequences:**
- Lose v3's deletion vectors and the newer type system. At ~15 GB neither is load-bearing.
- Reversible in one table property if v3 stabilises; the KB records what v3 would need.

---

### Decision 9: Flink 2.3, and Nessie via `catalog-impl` — not `catalog-type`

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |

**Context:** The design said "Flink 2.x" and assumed a Nessie catalog could be declared with
`'catalog-type'='nessie'`. Research refuted both, and the second was confirmed **independently by
two research buckets** reading `FlinkCatalogFactory` at tag `apache-iceberg-1.12.0` and at `main`:
the factory accepts only `hive`, `hadoop`, `rest` and throws
`"Unknown catalog-type: … (Must be 'hive', 'hadoop' or 'rest')"`. **Iceberg's own Flink
documentation contradicts its source code here.** Separately, Iceberg's support matrix puts
**Flink 2.0 and 2.1 at End of Life** (capped at Iceberg 1.11.0).

**Choice:** Pin **Flink 2.3** with `iceberg-flink-runtime-2.3-1.12.0.jar`, and declare the
catalog with `catalog-impl=org.apache.iceberg.nessie.NessieCatalog` — plus
`io-impl=org.apache.iceberg.aws.s3.S3FileIO` and `iceberg-aws-bundle` on the classpath.

**Rationale:** `catalog-impl` is the only route that works, and it is mutually exclusive with
`catalog-type`. `io-impl` is **not optional**: NessieCatalog's default FileIO is `HadoopFileIO`,
which silently takes the S3A path and fails without `hadoop-aws`. The Flink runtime jar bundles
`iceberg-nessie` but **not** the AWS SDK, hence `iceberg-aws-bundle`. `flink-s3-fs-hadoop` is
**not** needed — Flink's own S3 plugins serve checkpoints and HA, not Iceberg table I/O.

**Consequences:**
- Flink uses the **native** Nessie catalog while Trino uses `rest` and pyiceberg must use `rest`.
  Mixed-mode is deliberate; each engine's choice is forced (ADR-011).
- Flink 2.x uses `config.yaml`; `flink-conf.yaml` no longer exists.

---

### Decision 10: Apicurio Registry 3.x is a version floor, not a preference

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |

**Context:** The connector config in Code Pattern 1 sets only `url` and `auto-register`, and
Flink reads the topic with `avro-confluent`, which requires the schema id **in the payload**
(magic byte `0x0` + 4-byte big-endian id). Whether Apicurio writes that framing depends entirely
on serde defaults, and **those defaults flipped between majors**:

| Default | Apicurio 2.x | Apicurio 3.x |
|---|---|---|
| `headers.enabled` | `true` → id in **Kafka headers**, not the payload | **`false`** → id in payload |
| id handler | 8-byte | **4-byte** |
| `use-id` | `globalId` | **`contentId`** (what ccompat's `id` maps to) |
| Confluent wire format? | **No** | **Yes** |

So the config as written is **correct on 3.x by default and silently broken on 2.x** — while the
URL it used, `/apis/registry/v2`, pointed at 2.x. The 2.x remedy, `as-confluent=true`, was
**removed** in 3.x (migration guide: *"Confluent ID handler … **Removed**"*).

**Choice:** Pin Apicurio **3.x** (current **3.3.6**, 2026-11-27) and use **`/apis/registry/v3`**.
Record *why* the bare config suffices, so no one later "fixes" it by adding `as-confluent`.

**Rationale:** C6 is confirmed by source-level diff: Flink's `ConfluentSchemaRegistryCoder`
(`MAGIC_BYTE=0`, `ByteBuffer.allocate(4).putInt(id)`) and Apicurio's `AbstractSerializer` +
`Default4ByteIdHandler` produce **byte-identical** framing on 3.x. This resolves A-008.

**Consequences:**
- 3.x ships **one** image (`apicurio/apicurio-registry`, storage via `APICURIO_STORAGE_KIND`),
  not the 2.x `-mem`/`-sql`/`-kafkasql` trio; the UI is a **separate** container.
- Env prefix is `APICURIO_*`; 3.x **ignores** 2.x's `REGISTRY_*`. Health is `:9000/health/ready`,
  not on 8080.
- **Manifest row 31 shrinks:** Debezium 3.7/3.8 Connect images already bundle Apicurio 3.2.5 —
  set `APICURIO_REGISTRY=<url>` instead of installing a JAR.
- Never set `apicurio.ccompat.legacy-id-mode.enabled=true`: it flips ccompat `id`→`globalId`
  while the serde writes `contentId`, breaking Flink.

---

### Decision 11: Trino uses `iceberg.catalog.type=rest`; branching is driven by API, not SQL

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |

**Context:** Two open questions resolved together. (a) Trino can reach Nessie by either
`iceberg.catalog.type=nessie` or `=rest`; the `nessie` type **cannot create views**, and
dbt-trino's incremental temp relations default to views. (b) M5's write-audit-publish assumed
Trino/dbt could branch in SQL. Nessie's docs refute that, verbatim: *"Trino has no SQL support
for managing Nessie catalog-level branches and tags. **Create them with the Nessie CLI
instead.**"* But *"WAP therefore needs Spark"* is **also false** — branch create and merge are
drivable from Nessie's REST API (`POST /api/v2/trees`,
`POST /api/v2/trees/{branch}/history/merge`) or its CLI.

**Choice:** Trino uses **`iceberg.catalog.type=rest`**. M5's WAP is orchestrated by **Airflow
calling Nessie's REST API** — branch, then dbt writes to a catalog pinned to that branch, then
the quality gate, then merge.

**Rationale:** `rest` is the only Trino route that supports the views dbt needs, and it keeps
Spark out of the lab, which Phase 0 chose deliberately. Airflow driving branch lifecycle is also
the more honest teaching example: it separates catalog-level version control from SQL.

**Alternatives Rejected:**
1. `catalog.type=nessie` with `+views_enabled: false` — rejected: fights the adapter.
2. Add Spark for WAP — rejected: reintroduces the engine Phase 0 removed, for one feature.

**Consequences:**
- **Materialized views are unavailable on both `nessie` and `rest`** catalog types. Gold models
  must materialize as **tables**, never `materialized_view`.
- A Trino catalog's ref is **static file config**, so a per-run branch needs a pre-provisioned
  branch or Trino dynamic catalogs (`catalog.management=dynamic`).
- Nessie's Iceberg REST path still carries an **"experimental"** label upstream. Accepted, and
  recorded in the KB: pyiceberg has no alternative, and Flink does not use it (ADR-009).

---

### Decision 12: SeaweedFS replaces MinIO as the object store

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-03 |

**Context:** Phase 0 chose MinIO as the S3-compatible store. `/kb-build` research found two facts
that must be kept separate. **The licence is clean:** `minio/minio`'s LICENSE is **AGPL-3.0**,
OSI-approved across the whole tree, and no relicensing to BUSL or SSPL ever occurred. **The
supply chain is not:** the repository was **archived 2026-04-25** ("THIS REPOSITORY IS NO LONGER
MAINTAINED"), the community edition is distributed as **source only** with no pre-compiled
releases, and the official container images are **gone** — Docker Hub returns 404, quay.io 401,
`dl.min.io` 410. Community documentation now redirects into the proprietary AIStor product.
So `docker compose up` cannot pull a MinIO image at all, which breaks the one-command-start
success criterion **independently of licensing**.

**Choice:** Use **SeaweedFS** (Apache-2.0) as the object store.

**Rationale:** It is Apache-2.0 rather than AGPL — a licence improvement, not merely a lateral
move — actively maintained with official images, and DuckDB's own Iceberg documentation uses
SeaweedFS as its worked S3-compatible example, which is direct evidence of the integration this
lab needs. Keeping MinIO would mean teaching an archived tool as a *reference architecture*,
which A-013 (teaching correctness is the tie-breaker) rules against.

**Alternatives Rejected:**
1. **MinIO built from archived source** — rejected: adds a clone-and-build step to a
   one-command lab and presents an unmaintained dependency as exemplary. Licence passes;
   supply chain fails by design.
2. **Garage** — rejected: AGPL-3.0 (no licence gain) and, decisively, **no object versioning and
   no object lock**, with conditional writes undocumented — the riskiest option for Iceberg.
3. **Ceph RGW / Apache Ozone** — rejected as disproportionate for a single lab container.

**Consequences:**
- **The mental model changes and the KB must teach it.** SeaweedFS is master + volume server +
  filer with an S3 gateway on the filer — *not* a flat MinIO-style erasure store. Credentials
  come from an S3 identity JSON (`-s3.config`), not `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`.
- **The gating risk is RESOLVED — verified 2026-12-04.** Atomic conditional writes underpin safe
  Iceberg metadata commits, and SeaweedFS's support is **not best-effort**: `If-None-Match: *` maps
  to a `WriteCondition_IF_NOT_EXISTS` protobuf clause that the filer evaluates under an
  **exclusive per-path lock**, returning **412 `PreconditionFailed`** to the loser. Traced
  link-by-link in Go source at release tag **4.56**, and wired into **PutObject**,
  **CompleteMultipartUpload** and **CopyObject**. On a single node the ring owner is always the
  one filer, so the hardest concurrency case is trivially satisfied. Quality signals: unknown
  clause kinds **fail closed**, and there are dedicated regression tests at 4.56. **Replacing
  MinIO does not regress Iceberg commit safety.** Caveat: source-traced, **not empirically run** —
  the two-PUT test (`--if-none-match '*'` twice, assert 412 on the second) still belongs in M1.
- **Also corrected:** the widely repeated claim that SeaweedFS lacks object lock or versioning is
  **false** at 4.56 — both are implemented and object lock is genuinely enforced on the delete and
  batch-delete paths, in GOVERNANCE and COMPLIANCE modes. (Versioning should nonetheless stay
  **off** on the Iceberg bucket; Iceberg does not need it.)
- **Image is `chrislusf/seaweedfs`** (or `ghcr.io/chrislusf/seaweedfs`). `ghcr.io/seaweedfs/seaweedfs`
  **does not exist** (401). Pin tag **4.56** — releases are roughly weekly. Apache-2.0 confirmed
  from the LICENSE file. Health endpoint `/healthz` on 8333.
- **Four operational hazards the build must handle** (all source-verified, all in the KB):
  1. **`-dir` defaults to `os.TempDir()`** — omit it and ~15 GB of Iceberg data lands in `/tmp`.
     Must be set *and* volume-backed, including the filer's leveldb directory.
  2. **No `-s3.config` means NO AUTHENTICATION** — "no credentials = allow all" is deliberate, so a
     bad config path silently yields an open endpoint. Smoke-test after boot.
  3. **Port 8181 collides** — SeaweedFS ships its *own* built-in Iceberg REST catalog on 8181 plus a
     Lance server on 9101. Set both to `0`; this lab uses Nessie for branching.
  4. **`-autoCreateBucket` is admin-only** — a least-privilege identity cannot auto-create its
     bucket, so `bootstrap.sh` must create it explicitly (`weed shell` → `s3.bucket.create -name`).
- **Nessie's S3 credential wiring is resolved** (it blocked briefly): `...s3.default-options.access-key`
  holds a **secret name**, not a key. Grammar `urn:nessie-secret:<provider>:<secret-name>` where
  `<provider>` is fixed (`quarkus`, `vault`, …) and only the key prefix after it is user-chosen;
  the secret is then defined by `<prefix>.name` (access key ID) and `<prefix>.secret`. Set
  **`nessie.catalog.validate-secrets=true`** so a mis-wire fails at boot rather than on first commit.
- `platform/1-lakehouse/minio/` becomes `platform/1-lakehouse/seaweedfs/`; `bootstrap.sh`
  (manifest row 15) is rewritten against the identity JSON, and `mc` is no longer the bootstrap
  tool. **Exact configuration lands once the SeaweedFS research bucket reports** — this ADR
  records the decision, not yet the config.
- The verified MinIO research is retained as its own KB domain: a reader deciding *"should I use
  MinIO?"* needs the archive finding and the AGPL fact, and the lab's own "why not MinIO"
  narrative is a teaching asset.

---

### Decision 13: Postgres CDC prerequisites are a boot sequence, not two init scripts

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-04 |

**Context:** The manifest assumed two SQL files dropped into `/docker-entrypoint-initdb.d`
would make Postgres CDC-ready. Reading the generator refutes it on three counts, all verbatim
from `rcd-corp/docs/sources/postgres.md:28-33`: `generate` uses `if_exists="replace"`, so
"each table is **dropped and recreated**"; and "**No indexes, primary keys or foreign keys are
created** — `to_sql` doesn't emit them." A publication naming 16 tables cannot be created at
initdb time, when none of them exists. And with no primary key and the default
`REPLICA IDENTITY DEFAULT`, Postgres **rejects** `UPDATE`/`DELETE` on a published table — so
the mutator (ADR-014) and ADR-003's before-images are both blocked, not merely degraded.

**Choice:** Split the prerequisites by *when* they can hold, not by what they configure:

1. `wal_level=logical` — a **server parameter**, set on the Postgres `command:` in
   `compose.yaml`; it cannot be set from SQL.
2. `01_publication.sql` — initdb. `CREATE PUBLICATION rcd_pub FOR ALL TABLES` plus the
   `rcd_repl` role. Valid against an empty database, and it survives every DROP/CREATE.
3. `02_replica_identity.sql` — **post-`generate`**, run by the generator entrypoint via `psql`
   once the tables exist. Each `ALTER TABLE` is wrapped so a partial generate cannot abort it.
4. `message.key.columns` on the connector — Debezium has no PK metadata to infer keys from.

**Rationale:** Each step runs at the first moment it *can* succeed. `FOR ALL TABLES` is the only
publication form that is both valid at initdb and immune to the generator's DROP+recreate; the
explicit 16-table list survives as the connector's `table.include.list`, which is where AT-010
guards it anyway. Putting replica identity in the generator entrypoint ties it to the one event
that invalidates it — a `generate` run.

**Alternatives Rejected:**
1. **Explicit 16-table publication at initdb** — rejected: fails outright (no tables yet), and
   would be silently incomplete after any `generate`.
2. **Both files in `/docker-entrypoint-initdb.d`** — rejected: `02` would fail or no-op, and the
   failure surfaces much later as "the mutator cannot UPDATE", which reads as a mutator bug.
3. **Add primary keys to the sources** — rejected for the same reason ADR-003 rejected adding
   `updated_at`: DDL drift against a schema `rcd-corp/docs/sources/` documents and AT-010 guards.

**Consequences:**
- The generator entrypoint owns an ordered four-step boot, and that order is load-bearing:
  wait → `generate` (once, sentinel-guarded) → replica identity → `stream` forever.
- `02_replica_identity.sql` lives under `init/` but is **not** an initdb script. The path is kept
  for manifest continuity; `platform/0-sources/README.md` must say so plainly.
- `REPLICA IDENTITY FULL` on 16 tables makes every `u`/`d` event carry a full before-image.
  Accepted: it is what AT-004 needs, and the lab's volumes make the WAL cost irrelevant.
- A re-`generate` silently reverts replica identity, so AT-016's recovery procedure must re-run
  step 3. Documented in `RUNBOOK.md`.

---

### Decision 14: The mutator advances exactly one state per tick

| Attribute | Value |
|-----------|-------|
| **Status** | Accepted |
| **Date** | 2026-12-04 |

**Context:** The mutator reuses rcd-corp's state machines rather than reimplementing them, which
is right. But `StateMachine.run()` (`rcd-corp/rcd_data/utils/state_machines.py:16-34`) defaults
to `max_steps=20` and **loops until it reaches a terminal state** — that is what the generator
wants, because it is producing finished history. Called plainly from the mutator it would take
an order `pending → delivered` in a single `UPDATE`: one `u` event, one SCD2 version, and
AT-003's "≥2 versions of ≥1 `orders` row" unreachable. The bug would look like an SCD2 defect.

**Choice:** Wrap the call as `advance_once(machine, state, rng) = machine.run(start_state=state,
rng=rng, max_steps=1)` and never call `run()` directly. Skip the `UPDATE` when the drawn state
equals the current one.

**Rationale:** With `max_steps=1` the loop body executes once — returning early if the state is
already terminal, otherwise drawing exactly one transition — so a row walks
`pending → paid → picked → shipped` across successive ticks and every step becomes its own `u`
event, its own Bronze row and its own SCD2 version. Skipping no-op updates matters too: a no-op
`UPDATE` still emits a `u` event, which would add an SCD2 version in which nothing changed.

**Alternatives Rejected:**
1. **Reimplement the transition tables in `osslab`** — rejected: two copies of the same
   probabilities drift, and the point is to reuse the source system's own lifecycle.
2. **`run()` with its default `max_steps`** — rejected: collapses the history the lab exists to
   demonstrate.

**Consequences:**
- **Only 4 of the 6 state machines apply in M1.** `OrderLifecycle`, `TicketLifecycle`,
  `LeadPipeline` and `ShipmentTracking` drive Postgres tables; `RecruitmentFunnel` drives
  `recruitment_pipeline` (**CSV**) and `ProductionRunStatus` drives `production_runs`
  (**SQL Server**, so M2). Manifest row 61's "6 state machines" is corrected to 4.
- Time-to-terminal is now `MUTATE_INTERVAL` × transition count, so `MUTATE_INTERVAL=30` gives a
  visible multi-version history within a few minutes — which is what makes the lab teachable.
- A regression test must assert that `advance_once` from `pending` never returns a terminal
  state in one call; it is the only guard against someone "simplifying" the wrapper away.

---

## File Manifest

**Scope: M1 only.** M2–M5 files are deliberately absent; each milestone gets its own `/iterate` pass.

### Root and CI

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 1 | `README.md` | Create | Portfolio front door; layer quickstart | @code-documenter | 90 |
| 2 | `Makefile` | Create | One target per compose profile | @shell-script-specialist | 3 |
| 3 | `compose.yaml` | Create | Profile-gated stack: sources/lakehouse/batch/streaming/serving | @data-platform-engineer | None |
| 4 | `.env.example` | Create | Ports, credentials, `RCD_OUTPUT_DIR`, profile | (general) | 3 |
| 5 | `.gitignore` | Create | Exclude `.venv`, `output/`, secrets | (general) | None |
| 6 | `.dockerignore` | Create | Shrink build contexts | (general) | None |
| 7 | `LICENSE` | Create | MIT, matching rcd-corp | (general) | None |
| 8 | `pyproject.toml` | Create | Workspace root: ruff, pytest, mypy config | @python-developer | None |
| 9 | `.github/workflows/ci.yml` | Create | ruff + pytest unit + contracts + dbt parse | @ci-cd-specialist | 8, 72 |

### platform/0-sources

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 10 | `platform/0-sources/README.md` | Create | Why oss-lab owns the source containers | @code-documenter | None |
| 11 | `platform/0-sources/postgres/init/01_publication.sql` | Create | `CREATE PUBLICATION rcd_pub FOR ALL TABLES` + the replication role. **Not an explicit 16-table list** — no table exists at initdb time and `generate` is DROP+recreate (ADR-013) | @sql-optimizer | None |
| 12 | `platform/0-sources/postgres/init/02_replica_identity.sql` | Create | `REPLICA IDENTITY FULL` → before-images for `u`/`d`, and the only thing that makes `UPDATE`/`DELETE` legal at all. **Applied post-`generate` by the generator entrypoint — NOT mounted into `/docker-entrypoint-initdb.d`** (ADR-013) | @sql-optimizer | 11, 14 |
| 13 | `platform/0-sources/generator/Dockerfile` | Create | Install `rcd-data` from `../rcd-corp` | @data-platform-engineer | None |
| 14 | `platform/0-sources/generator/entrypoint.sh` | Create | `generate` once, then `stream` forever (never re-generate) | @shell-script-specialist | 13 |

### platform/1-lakehouse

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 15 | `platform/1-lakehouse/seaweedfs/bootstrap.sh` | Create | Create `lakehouse` bucket + S3 identity JSON (ADR-012; **not** `mc`) | @shell-script-specialist | None |
| 16 | `platform/1-lakehouse/nessie/README.md` | Create | Catalog config, branch strategy for M5 | @lakehouse-architect | None |
| 17 | `platform/1-lakehouse/trino/etc/config.properties` | Create | Coordinator+worker single node | @data-platform-engineer | None |
| 18 | `platform/1-lakehouse/trino/etc/jvm.config` | Create | Heap sized for the 15 GB budget | @data-platform-engineer | None |
| 19 | `platform/1-lakehouse/trino/etc/node.properties` | Create | Node identity | (general) | None |
| 20 | `platform/1-lakehouse/trino/etc/log.properties` | Create | Log levels | (general) | None |
| 21 | `platform/1-lakehouse/trino/etc/catalog/iceberg.properties` | Create | Iceberg via Nessie **`catalog.type=rest`** (ADR-011) + SeaweedFS S3 via **`fs.s3.enabled=true`** (renamed in Trino 481) | @lakehouse-architect | 16 |
| 22 | `platform/1-lakehouse/trino/etc/catalog/postgres.properties` | Create | Live source federation (AT-006) | @data-platform-engineer | None |
| 23 | `platform/1-lakehouse/iceberg/bootstrap.sql` | Create | `CREATE SCHEMA bronze, silver, gold` + `_ingest_state` | @lakehouse-architect | 21 |

### platform/2-batch

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 24 | `platform/2-batch/airflow/Dockerfile` | Create | Airflow 3.x + osslab + dbt-trino + duckdb + pyiceberg | @airflow-specialist | 44 |
| 25 | `platform/2-batch/airflow/requirements.txt` | Create | Pinned deps | @airflow-specialist | None |
| 26 | `platform/2-batch/airflow/airflow.cfg` | Create | `dags_folder=/opt/airflow/dags`, asset config | @airflow-specialist | None |
| 27 | `platform/2-batch/airflow/connections.yaml` | Create | **trino, seaweedfs only.** `minio` → `seaweedfs` (ADR-012); the `connect` and `flink-gateway` connections are removed — ADR-007 keeps Airflow out of the realtime path and no M1 DAG imports those clients | @airflow-specialist | None |

### platform/3-streaming

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 28 | `platform/3-streaming/kafka/README.md` | Create | KRaft notes, no ZooKeeper | @streaming-engineer | None |
| 29 | `platform/3-streaming/kafka/topics.sh` | Create | Pre-create topics: partitions, retention | @streaming-engineer | None |
| 30 | `platform/3-streaming/apicurio/README.md` | Create | Why not Confluent SR (licence) | @code-documenter | None |
| 31 | `platform/3-streaming/connect/Dockerfile` | Create | Debezium PG connector + Apicurio Avro converter | @streaming-engineer | None |
| 32 | `platform/3-streaming/connect/connect-distributed.properties` | Create | Converters, internal topics | @streaming-engineer | 31 |
| 33 | `platform/3-streaming/connect/register.sh` | Create | **Init:** idempotent `PUT` of every `connector.json` | @shell-script-specialist | 32, 56 |
| 34 | `platform/3-streaming/flink/Dockerfile` | Create | iceberg-flink-runtime, kafka, nessie, avro jars | @streaming-engineer | None |
| 35 | `platform/3-streaming/flink/conf/config.yaml` | Create | Checkpointing 30 s, RocksDB state, parallelism 2. **`config.yaml`, not `flink-conf.yaml`** — the latter does not exist in Flink 2.x (ADR-009) | @spark-streaming-architect | 34 |
| 36 | `platform/3-streaming/flink/conf/log4j-console.properties` | Create | Log config | (general) | None |
| 37 | `platform/3-streaming/flink/submit.sh` | Create | **Init:** submit every `pipelines/*/flink/*.sql` | @shell-script-specialist | 35, 57, 58 |
| 38 | `platform/3-streaming/alerts/streaming-rules.yml` | Create | Prometheus: connector down, lag, checkpoint age | @streaming-engineer | None |

### platform/4-serving

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 39 | `platform/4-serving/superset/Dockerfile` | Create | + Trino driver | (general) | None |
| 40 | `platform/4-serving/superset/superset_config.py` | Create | Secret key, feature flags, no auth | (general) | None |
| 41 | `platform/4-serving/superset/bootstrap/databases.yaml` | Create | Trino connection, auto-imported | (general) | 39 |
| 42 | `platform/4-serving/superset/bootstrap/dashboards/revenue.yaml` | Create | Gold mart dashboard, zero manual setup | (general) | 41, 69 |
| 43 | `platform/4-serving/grafana/provisioning/datasources/prometheus.yaml` | Create | Pipeline-health datasource | (general) | 38 |

### libs/osslab

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 44 | `libs/osslab/pyproject.toml` | Create | Installable package metadata | @python-developer | None |
| 45 | `libs/osslab/README.md` | Create | Why logic lives here, not in DAGs | @code-documenter | None |
| 46 | `libs/osslab/src/osslab/**/__init__.py` | Create | 6 package markers | (general) | 44 |
| 47 | `libs/osslab/src/osslab/config.py` | Create | Typed `pipeline.yml` + env loading | @python-developer | 44 |
| 48 | `libs/osslab/src/osslab/contracts.py` | Create | Load/validate `schema.yml` | @data-contracts-engineer | 44 |
| 49 | `libs/osslab/src/osslab/observability.py` | Create | Prometheus metrics: rows, lag, freshness | @python-developer | 44 |
| 50 | `libs/osslab/src/osslab/lakehouse/catalog.py` | Create | Nessie/Iceberg catalog handle | @lakehouse-architect | 44 |
| 51 | `libs/osslab/src/osslab/lakehouse/maintenance.py` | Create | optimize / expire_snapshots / remove_orphans | @lakehouse-architect | 50 |
| 52 | `libs/osslab/src/osslab/ingest/discover.py` | Create | File discovery diffed against `_ingest_state` (ADR-006) | @python-developer | 50 |
| 53 | `libs/osslab/src/osslab/ingest/duck.py` | Create | DuckDB readers: parquet / csv / xlsx → Arrow | @ai-data-engineer | 47 |
| 54 | `libs/osslab/src/osslab/ingest/iceberg.py` | Create | pyiceberg commit + conflict retry (ADR-005) | @lakehouse-architect | 50, 53 |
| 55 | `libs/osslab/src/osslab/dags/assets.py` | Create | `Asset("iceberg://bronze/<table>")` helpers | @airflow-specialist | 44 |
| 56 | `libs/osslab/src/osslab/connect/client.py` | Create | Connect REST client (tests + register.sh) | @streaming-engineer | 44 |
| 57 | `libs/osslab/src/osslab/flink/client.py` | Create | SQL Gateway submit + checkpoint health | @streaming-engineer | 44 |
| 58 | `libs/osslab/src/osslab/dags/files.py` | Create | `build_file_dag(spec_dir)` — the batch executor | @airflow-specialist | 52, 53, 54, 55 |
| 59 | `libs/osslab/src/osslab/dags/warehouse.py` | Create | `build_dbt_dag()` — asset-triggered silver→gold | @airflow-specialist | 55 |
| 60 | `libs/osslab/src/osslab/dags/maintenance.py` | Create | `build_maintenance_dag()` — lakehouse-wide upkeep | @airflow-specialist | 51 |
| 61 | `libs/osslab/src/osslab/mutate/lifecycles.py` | Create | Import the **4** rcd-corp state machines that drive Postgres tables, and advance one step per tick (ADR-014) | @python-developer | 44 |
| 62 | `libs/osslab/src/osslab/mutate/runner.py` | Create | SELECT non-terminal → UPDATE; rare DELETE | @python-developer | 61 |

### services/mutator

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 63 | `services/mutator/Dockerfile` | Create | Installs osslab | @data-platform-engineer | 44 |
| 64 | `services/mutator/entrypoint.sh` | Create | Loop every `MUTATE_INTERVAL` | @shell-script-specialist | 62 |
| 65 | `services/mutator/README.md` | Create | The insert-only finding and why this exists | @code-documenter | None |

### pipelines

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 66 | `pipelines/README.md` | Create | Pipeline anatomy; why streaming dirs have no `dag.py` | @code-documenter | None |
| 67 | `pipelines/cdc_postgres/README.md` | Create | "This pipeline has no DAG — here's why" | @code-documenter | None |
| 68 | `pipelines/cdc_postgres/pipeline.yml` | Create | 16 tables, PKs, topics, bronze targets | @streaming-engineer | None |
| 69 | `pipelines/cdc_postgres/connector.json` | Create | Debezium config per ADR-004 | @streaming-engineer | 11, 12 |
| 70 | `pipelines/cdc_postgres/schema.yml` | Create | Column contract ← `docs/sources/postgres.md` | @data-contracts-engineer | None |
| 71 | `pipelines/cdc_postgres/flink/01_sources.sql` | Create | Kafka tables, `avro-confluent`, insert-only | @streaming-engineer | 68 |
| 72 | `pipelines/cdc_postgres/flink/02_bronze.sql` | Create | `INSERT INTO bronze` append + lineage cols | @streaming-engineer | 71, 23 |
| 73 | `pipelines/files_parquet/README.md` | Create | Incremental discovery, stale-file hazard | @code-documenter | None |
| 74 | `pipelines/files_parquet/pipeline.yml` | Create | 6 tables, glob, `discovery: incremental`, PKs | @pipeline-architect | None |
| 75 | `pipelines/files_parquet/schema.yml` | Create | Contract incl. `web_sessions.session_id` exception | @data-contracts-engineer | None |
| 76 | `pipelines/files_parquet/dag.py` | Create | 3 lines → `build_file_dag` | @airflow-specialist | 58, 74 |
| 77 | `pipelines/_platform/warehouse_dag.py` | Create | 3 lines → `build_dbt_dag` | @airflow-specialist | 59 |
| 78 | `pipelines/_platform/maintenance_dag.py` | Create | 3 lines → `build_maintenance_dag` | @airflow-specialist | 60 |

### warehouse (dbt-trino)

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 79 | `warehouse/dbt_project.yml` | Create | Project config, materialisations per layer | @dbt-specialist | None |
| 80 | `warehouse/profiles.yml` | Create | dbt-trino target | @dbt-specialist | 21 |
| 81 | `warehouse/packages.yml` | Create | dbt_utils | @dbt-specialist | None |
| 82 | `warehouse/README.md` | Create | Why no `snapshots/` (ADR-002) | @code-documenter | None |
| 83 | `warehouse/models/sources/bronze_postgres.yml` | Create | Declare Bronze CDC log tables | @dbt-specialist | 72 |
| 84 | `warehouse/models/sources/bronze_files.yml` | Create | Declare Bronze file tables | @dbt-specialist | 76 |
| 85 | `warehouse/macros/cdc_latest.sql` | Create | Dedupe to current state by `_cdc_lsn` | @dbt-specialist | None |
| 86 | `warehouse/macros/cdc_scd2.sql` | Create | SCD2 window over the log (ADR-002) | @schema-designer | None |
| 87 | `warehouse/macros/iceberg_table.sql` | Create | Partitioning + table properties | @lakehouse-architect | None |
| 88 | `warehouse/models/silver/stg/stg_pg__orders.sql` | Create | Current-state view of `bronze.orders` | @dbt-specialist | 85 |
| 89 | `warehouse/models/silver/stg/stg_pg__customers.sql` | Create | Current-state view | @dbt-specialist | 85 |
| 90 | `warehouse/models/silver/stg/stg_files__web_sessions.sql` | Create | Keyed on `session_id`, not `id` | @dbt-specialist | 84 |
| 91 | `warehouse/models/silver/scd_orders.sql` | Create | SCD2 history — satisfies AT-003 | @schema-designer | 86 |
| 92 | `warehouse/models/silver/core/dim_customer.sql` | Create | Conformed dimension | @schema-designer | 89 |
| 93 | `warehouse/models/silver/core/fct_orders.sql` | Create | Order fact, partitioned by `date` | @schema-designer | 88, 92 |
| 94 | `warehouse/models/silver/silver.yml` | Create | Tests, contracts, descriptions | @data-quality-analyst | 88-93 |
| 95 | `warehouse/models/gold/sales/mart_revenue_daily.sql` | Create | BI mart for Superset | @dbt-specialist | 93 |
| 96 | `warehouse/models/gold/gold.yml` | Create | Exposures → Superset dashboard | @dbt-specialist | 95 |
| 97 | `warehouse/tests/assert_scd2_no_overlap.sql` | Create | 0 overlapping validity windows | @data-quality-analyst | 91 |
| 98 | `warehouse/tests/assert_no_orphan_order_items.sql` | Create | 0 orphan FKs in Silver core | @data-quality-analyst | 93 |

### tests

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 99 | `tests/conftest.py` | Create | Fixtures: temp catalog, sample Arrow tables | @test-generator | 44 |
| 100 | `tests/unit/test_discover.py` | Create | Discovery vs `_ingest_state`, stale files | @test-generator | 52 |
| 101 | `tests/unit/test_duck_readers.py` | Create | parquet/csv/xlsx readers, null handling | @test-generator | 53 |
| 102 | `tests/unit/test_pipeline_spec.py` | Create | `pipeline.yml` parsing, PK required | @test-generator | 47 |
| 103 | `tests/unit/test_lifecycles.py` | Create | Mutator transitions stay in-machine | @test-generator | 61 |
| 104 | `tests/contracts/test_schema_matches_rcd_docs.py` | Create | AT-010 drift guard across repos | @data-contracts-engineer | 70, 75 |
| 105 | `tests/contracts/test_every_source_has_a_pipeline.py` | Create | Mirrors rcd-corp's `validate_routes` | @data-contracts-engineer | 68, 74 |
| 106 | `tests/contracts/test_no_dag_in_streaming_pipelines.py` | Create | AT-011 structural guard | @test-generator | 67 |
| 107 | `tests/integration/test_cdc_postgres.py` | Create | AT-002/003/004: c/u/d → bronze → SCD2 | @test-generator | 72, 91 |
| 108 | `tests/integration/test_files_parquet.py` | Create | AT-001/008/009/014 | @test-generator | 76 |
| 109 | `tests/integration/test_trino_federation.py` | Create | AT-006 single-statement federation | @test-generator | 22 |
| 110 | `tests/e2e/test_spine.py` | Create | AT-005 Airflow-stopped + full spine | @test-generator | all |

### docs

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 111 | `docs/ARCHITECTURE.md` | Create | Diagram + why two serving engines | @code-documenter | None |
| 112 | `docs/RUNBOOK.md` | Create | Start/stop, CDC prereqs, generate-vs-capture, parquet reset | @code-documenter | None |
| 113 | `docs/TEACHING.md` | Create | Numbered walkthrough (layout Option D, as docs) | @code-documenter | 111 |
| 114 | `docs/TOOL_EVALUATION.md` | Create | Market-winner table + rejected options | @code-documenter | None |
| 115 | `docs/decisions/001..014-*.md` | Create | **14** ADRs (7 from Phase 0, 5 added in revision 1.2, 2 in revision 1.3) | @code-documenter | None |

### Additions (revision 1.3)

Files the design requires but the original manifest never listed. Surfaced by `/breakdown`.

| # | File | Action | Purpose | Agent | Dependencies |
|---|------|--------|---------|-------|--------------|
| 116 | `platform/1-lakehouse/seaweedfs/s3.json` | Create | S3 identity JSON — the ADR-012 replacement for `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`; without it the endpoint is **unauthenticated** | @data-platform-engineer | None |
| 117 | `platform/1-lakehouse/nessie/application.properties` | Create | Warehouse location, S3 endpoint and the `urn:nessie-secret:` credential indirection + `validate-secrets=true`. Mounted rather than set via env, because the env-var spelling is unverified upstream | @lakehouse-architect | 15, 116 |
| 118 | `platform/5-observability/prometheus/prometheus.yml` | Create | Scrape jobs (connect, flink, seaweedfs `:9324`, kafka-exporter, pushgateway) + `rule_files` | @streaming-engineer | 38 |
| 119 | `platform/4-serving/grafana/provisioning/dashboards/pipeline-health.json` | Create | Connector state, lag, checkpoint age, mutation rate, `bronze_freshness_seconds` | (general) | 118 |
| 120 | `platform/4-serving/grafana/provisioning/dashboards/iceberg-files.json` | Create | `iceberg_data_files` per table over time — the panel AT-012's "visible in Grafana" clause needs | (general) | 118, 51 |
| 121 | `libs/osslab/src/osslab/dags/watcher.py` | Create | Polls Iceberg snapshot ids and emits `Asset("iceberg://bronze/<table>")` — **proposed** default for Open Question #5 / A-007 | @airflow-specialist | 50, 55 |
| 122 | `pipelines/_platform/bronze_watcher_dag.py` | Create | 3 lines → `build_bronze_watcher_dag` — **proposed**, see row 121 | @airflow-specialist | 121 |

**Total Files: 122 manifest rows** (row 46 covers 6 `__init__.py`; row 115 covers 14 ADR files) → **~140 actual files** in M1.

---

## Agent Assignment Rationale

> Agents discovered by scanning `.claude/agents/**/*.md` — 71 available across 10 categories.

| Agent | Files Assigned | Why This Agent |
|-------|----------------|----------------|
| @streaming-engineer | 28, 29, 31, 32, 34, 38, 56, 57, 68, 69, 71, 72 | Owns Flink/Kafka/Debezium/CDC — its KB domain (`streaming`) supplies every pattern in the realtime path |
| @airflow-specialist | 24-27, 55, 58, 59, 60, 76, 77, 78 | Airflow 3.x asset-aware scheduling and DAG factories are its stated specialism; asset wiring is the subtle part |
| @dbt-specialist | 79-85, 87-90, 95, 96 | dbt models, macros and project config; `dbt` KB domain |
| @schema-designer | 86, 91, 92, 93 | SCD types and dimensional modelling — the SCD2 macro and conformed dims are exactly its brief |
| @lakehouse-architect | 16, 21, 23, 50, 51, 54, 87 | Iceberg operations, catalog setup, compaction; `lakehouse` KB domain |
| @test-generator | 99-103, 106-110 | pytest fixtures and parametrised suites |
| @data-contracts-engineer | 48, 70, 75, 104, 105 | Schema governance and contract enforcement — the cross-repo drift guard is its core use case |
| @data-quality-analyst | 94, 97, 98 | dbt tests and quality gates |
| @python-developer | 8, 47, 49, 52, 61, 62 | General Python: typed config, metrics, mutator logic |
| @shell-script-specialist | 2, 14, 15, 33, 37, 64 | Production-grade bash: init scripts, bootstrap, Makefile |
| @data-platform-engineer | 3, 13, 17, 18, 22, 63 | Compose topology and infrastructure provisioning |
| @code-documenter | 1, 10, 16, 30, 45, 65, 66, 67, 73, 82, 111-115 | READMEs, ADRs, architecture docs |
| @sql-optimizer | 11, 12 | Cross-dialect SQL; publication and replica-identity DDL |
| @ci-cd-specialist | 9 | GitHub Actions pipelines |
| @spark-streaming-architect | 35 | Named in KB for `high-availability-throughput` and checkpoint/SLO sizing — the right reader for Flink's `config.yaml` |
| @ai-data-engineer | 53 | DuckDB/Arrow ingestion |
| @pipeline-architect | 74 | Pipeline spec design |
| **(general)** | 4-7, 19, 20, 36, 39-43, 46 | Boilerplate, log configs, Superset/Grafana provisioning — **no Trino/ClickHouse/MinIO/Superset/Grafana specialist exists** |

**Agent-coverage gap (carried from DEFINE):** the five ungrounded tool slots have no agent *and* no KB domain. Trino config (17-22) is assigned to @data-platform-engineer and @lakehouse-architect as nearest fits, but they will be working without domain patterns. Superset and Grafana provisioning (39-43) falls to `(general)`. **This is the single largest risk to build quality.**

---

## Code Patterns

### Pattern 1: Debezium connector — unwrap to an insert-only topic (ADR-004)

```json
{
  "name": "cdc-postgres",
  "config": {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "database.hostname": "postgres",
    "database.port": "5432",
    "database.user": "rcd",
    "database.password": "${file:/secrets/pg.properties:password}",
    "database.dbname": "rcd_corp",
    "topic.prefix": "rcd",
    "plugin.name": "pgoutput",
    "publication.name": "rcd_pub",
    "slot.name": "rcd_slot",
    "table.include.list": "public.orders,public.customers,public.order_items",
    "publication.autocreate.mode": "disabled",
    "message.key.columns": "public.products:sku;public.orders:id;public.customers:id;public.order_items:id",

    "schema.history.internal.kafka.bootstrap.servers": "kafka:9092",
    "schema.history.internal.kafka.topic": "schema-changes.rcd",

    "key.converter": "io.apicurio.registry.utils.converter.AvroConverter",
    "key.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v3",
    "key.converter.apicurio.registry.auto-register": "true",
    "value.converter": "io.apicurio.registry.utils.converter.AvroConverter",
    "value.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v3",
    "value.converter.apicurio.registry.auto-register": "true",

    "transforms": "unwrap",
    "transforms.unwrap.type": "io.debezium.transforms.ExtractNewRecordState",
    "transforms.unwrap.drop.tombstones": "true",
    "transforms.unwrap.delete.handling.mode": "rewrite",
    "transforms.unwrap.add.fields": "op,source.ts_ms,source.lsn",

    "snapshot.mode": "initial",
    "incremental.snapshot.enabled": "true"
  }
}
```

> `drop.tombstones: true` deliberately diverges from KB `streaming/patterns/cdc-patterns.md`, which pairs with an upsert sink. With an append-only Bronze, null-valued tombstones cannot be deserialized by the Avro reader.

> `message.key.columns` is **not optional** (ADR-013): the sources have no primary keys, so
> without it every record is null-keyed. Note the key column — **`products` is keyed on `sku`**
> (`rcd-corp/docs/sources/postgres.md:108`), every other Postgres table on `id`. Build expands
> `table.include.list` and `message.key.columns` to all 16 tables.
> `publication.autocreate.mode: disabled` stops Debezium replacing the `FOR ALL TABLES`
> publication that `01_publication.sql` already created.

### Pattern 2: Flink SQL — insert-only Kafka source → append Bronze

```sql
-- pipelines/cdc_postgres/flink/01_sources.sql
CREATE TABLE kafka_orders (
    id              STRING,
    customer_id     STRING,
    store_id        STRING,
    channel         STRING,
    status          STRING,
    subtotal        DOUBLE,
    total           DOUBLE,
    currency        STRING,
    created_at      TIMESTAMP(3),
    `date`          DATE,
    __op            STRING,       -- from add.fields: c | u | d | r
    __source_ts_ms  BIGINT,
    __source_lsn    BIGINT,
    __deleted       STRING        -- 'true' when delete.handling.mode=rewrite
) WITH (
    'connector'                        = 'kafka',
    'topic'                            = 'rcd.public.orders',
    'properties.bootstrap.servers'     = 'kafka:9092',
    'properties.group.id'              = 'flink-bronze-orders',
    'scan.startup.mode'                = 'earliest-offset',
    -- plain avro-confluent, NOT debezium-avro-confluent: an insert-only stream
    'value.format'                     = 'avro-confluent',
    'value.avro-confluent.url'         = 'http://apicurio:8080/apis/ccompat/v7'
);
```

```sql
-- pipelines/cdc_postgres/flink/02_bronze.sql
SET 'execution.checkpointing.interval' = '30s';
SET 'pipeline.name' = 'bronze-cdc-postgres';

INSERT INTO iceberg.bronze.orders
SELECT
    id, customer_id, store_id, channel, status,
    subtotal, total, currency, created_at, `date`,
    __op                                     AS _cdc_op,
    __source_ts_ms                           AS _cdc_ts_ms,
    __source_lsn                             AS _cdc_lsn,
    (__deleted = 'true')                     AS _cdc_deleted,
    CURRENT_TIMESTAMP                        AS _ingested_at,
    'postgres'                               AS _source_system
FROM kafka_orders;
```

### Pattern 3: `pipeline.yml` — the only thing that differs between pipelines

```yaml
# pipelines/files_parquet/pipeline.yml
name: files_parquet
mode: batch
schedule: "@hourly"

source:
  system: files
  format: parquet
  root: "${RCD_OUTPUT_DIR}/parquet"
  path: "{table}/"
  discovery: incremental        # new stream_<ms>.parquet per tick; see ADR-006

bronze:
  namespace: bronze
  write_mode: append
  partition_by: ["days(_ingested_at)"]

tables:
  - { name: web_sessions,         pk: [session_id] }   # NOT `id` — the one exception
  - { name: shopping_cart_events, pk: [id] }
  - { name: campaign_events,      pk: [id] }
  - { name: email_events,         pk: [id] }
  - { name: ab_test_exposures,    pk: [id] }
  - { name: inventory_snapshots,  pk: [id] }
```

### Pattern 4: Thin DAG — every batch pipeline is identical

```python
# pipelines/files_parquet/dag.py
from pathlib import Path

from osslab.dags import build_file_dag

dag = build_file_dag(spec_dir=Path(__file__).parent)
```

### Pattern 5: DuckDB reads, pyiceberg commits (ADR-005)

```python
# libs/osslab/src/osslab/ingest/duck.py
import duckdb
import pyarrow as pa

_READERS = {
    "parquet": "read_parquet({src})",
    "csv": "read_csv_auto({src})",
    "xlsx": "st_read({src})",          # requires the spatial/excel extension
}


def read_files(paths: list[str], fmt: str) -> pa.Table:
    """Read source files into an Arrow table. Zero transformation — Bronze is raw."""
    if fmt not in _READERS:
        raise ValueError(f"unsupported source format: {fmt}")
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    if fmt == "xlsx":
        con.execute("INSTALL spatial; LOAD spatial;")
    src = "[" + ", ".join(repr(p) for p in paths) + "]"
    expr = _READERS[fmt].format(src=src)
    return con.execute(f"SELECT * FROM {expr}").arrow()  # noqa: S608 - fmt is allow-listed
```

```python
# libs/osslab/src/osslab/ingest/iceberg.py
import datetime as dt

import pyarrow as pa
import pyarrow.compute as pc
from pyiceberg.exceptions import CommitFailedException


def append_to_bronze(
    catalog, table_id: str, data: pa.Table, source_file: str, source_system: str,
    retries: int = 3,
) -> int:
    """Append raw rows plus lineage columns. Never merges — see ADR-001."""
    n = data.num_rows
    enriched = (
        data
        .append_column("_ingested_at", pa.array([dt.datetime.now(dt.UTC)] * n, pa.timestamp("us", tz="UTC")))
        .append_column("_source_file", pa.array([source_file] * n, pa.string()))
        .append_column("_source_system", pa.array([source_system] * n, pa.string()))
    )
    table = catalog.load_table(table_id)
    for attempt in range(retries):
        try:
            table.append(enriched)
            return n
        except CommitFailedException:
            if attempt == retries - 1:
                raise
            table.refresh()
    return n
```

### Pattern 6: dbt macros — current state and SCD2 from one log

```sql
-- warehouse/macros/cdc_latest.sql
-- Collapse the Bronze change log to current state: last event per PK by LSN,
-- dropping rows whose final event was a delete.
{% macro cdc_latest(source_relation, pk_cols) %}
with ranked as (
    select
        *,
        row_number() over (
            partition by {{ pk_cols | join(', ') }}
            order by _cdc_lsn desc
        ) as _rn
    from {{ source_relation }}
)
-- dbt_utils.star, NOT `select * exclude (_rn)`: EXCLUDE is DuckDB/Snowflake
-- syntax and Trino has no EXCLUDE/EXCEPT projection form. `_rn` is absent from
-- source_relation, so star() over the source yields exactly the columns wanted.
select {{ dbt_utils.star(from=source_relation) }}
from ranked
where _rn = 1
  and not _cdc_deleted
{% endmacro %}
```

```sql
-- warehouse/macros/cdc_scd2.sql
-- SCD2 straight from the change log. Every version is preserved, because
-- Bronze kept every event (ADR-001) — unlike dbt snapshot, which would sample.
{% macro cdc_scd2(source_relation, pk_cols, tracked_cols) %}
{#- Trino does not implicitly cast for `||`: each tracked column must be cast to
    varchar individually, or a double column (e.g. `total`) raises a type error. -#}
{%- set fingerprint %}
    {%- for c in tracked_cols %}cast({{ c }} as varchar){{ " || '|' || " if not loop.last }}{% endfor %}
{%- endset %}
with events as (
    select
        {{ pk_cols | join(', ') }},
        {{ tracked_cols | join(', ') }},
        _cdc_lsn,
        _cdc_deleted,
        -- / 1e3, NOT / 1000: bigint integer division truncates to whole seconds,
        -- collapsing two updates in the same second to an identical valid_from.
        cast(from_unixtime(_cdc_ts_ms / 1e3) as timestamp(6)) as _event_ts
    from {{ source_relation }}
),
changed as (
    -- keep only events where a tracked column actually changed
    select *,
        lag({{ fingerprint }}) over (
            partition by {{ pk_cols | join(', ') }} order by _cdc_lsn
        ) as _prev_fingerprint,
        {{ fingerprint }} as _fingerprint
    from events
)
select
    {{ pk_cols | join(', ') }},
    {{ tracked_cols | join(', ') }},
    _event_ts as valid_from,
    lead(_event_ts) over (
        partition by {{ pk_cols | join(', ') }} order by _cdc_lsn
    ) as valid_to,
    lead(_event_ts) over (
        partition by {{ pk_cols | join(', ') }} order by _cdc_lsn
    ) is null as is_current,
    _cdc_deleted as is_deleted
from changed
where _prev_fingerprint is null or _prev_fingerprint <> _fingerprint
{% endmacro %}
```

```sql
-- warehouse/models/silver/scd_orders.sql — satisfies AT-003
{{ config(materialized='incremental', unique_key=['id', 'valid_from']) }}
{{ cdc_scd2(source('bronze', 'orders'), ['id'], ['status', 'total', 'currency']) }}
```

### Pattern 7: Configuration structure

```yaml
# .env.example (excerpt)
COMPOSE_PROFILES=sources,lakehouse,batch          # add streaming,serving as needed

RCD_OUTPUT_DIR=../rcd-corp/output
RCD_PROFILE=demo                                  # demo | standard

POSTGRES_USER=rcd
POSTGRES_PASSWORD=rcd
POSTGRES_DB=rcd_corp

# SeaweedFS S3 credentials — supplied via the -s3.config identity JSON (ADR-012),
# not via MINIO_ROOT_USER/MINIO_ROOT_PASSWORD.
S3_ACCESS_KEY=lakehouse
S3_SECRET_KEY=lakehouse-dev-secret
LAKEHOUSE_BUCKET=lakehouse

NESSIE_URI=http://nessie:19120/iceberg/main
TRINO_HOST=trino
TRINO_PORT=8080

MUTATE_INTERVAL=30                                # seconds between mutation ticks
MUTATE_DELETE_RATE=0.01                           # fraction of picks that become DELETEs
FLINK_CHECKPOINT_INTERVAL=30s
```

---

## Data Flow

```text
1. generator: rcd-data generate --sink native   (ONCE — never again while capturing)
   │
   ▼
2. generator: rcd-data stream                   (forever; INSERTs only)
   │
   ├──▶ Postgres (16 tables)  ──┐
   └──▶ output/parquet/*.parquet │   new stream_<ms>.parquet per tick
                                 │
3. mutator (every 30 s): SELECT non-terminal rows
   │                     → UPDATE status via OrderLifecycle
   │                     → occasional DELETE (erasure)
   ▼
4. Postgres WAL ──▶ Debezium (unwrap SMT) ──▶ Kafka rcd.public.*   [c|u|d + lsn]
   │
   ▼
5. Flink: INSERT INTO iceberg.bronze.* SELECT ... (APPEND, + lineage cols)
   │
   ▼                                    6. Airflow files_parquet DAG (@hourly):
   bronze.orders  (change log)             discover vs _ingest_state
   bronze.customers                        → DuckDB read → pyiceberg append
   │                                       → bronze.web_sessions
   │                                          │
   └──────────────┬───────────────────────────┘
                  ▼
7. Bronze assets updated ──▶ warehouse DAG (asset-triggered)
                  │
                  ├─▶ silver.stg_*     cdc_latest()  → current state
                  ├─▶ silver.scd_*     cdc_scd2()    → full history
                  ├─▶ silver.core.*    dims + facts
                  └─▶ gold.*           marts
                  ▼
8. Trino serves gold + federates live Postgres ──▶ Superset
9. maintenance DAG (@daily): optimize, expire_snapshots, remove_orphan_files
```

---

## Integration Points

| External System | Integration Type | Authentication |
|-----------------|-----------------|----------------|
| rcd-corp generator | Python package installed from `../rcd-corp` | None (local path) |
| rcd-corp `docs/sources/*.md` | Read-only file reads by the contract test | None |
| Postgres (source) | Logical replication slot + SQLAlchemy | User/password from env |
| Kafka Connect | REST API (`PUT /connectors/{name}/config`) | None (local network) |
| Flink SQL Gateway | REST API (statement submission) | None |
| Apicurio Registry | Confluent-compatible REST (`/apis/ccompat/v7`) | None |
| SeaweedFS | S3 API via pyiceberg / Trino / Flink / DuckDB | Access key/secret from the S3 identity JSON (ADR-012) |
| Nessie | Iceberg REST catalog | None |
| Trino | HTTP + dbt-trino adapter | User header only |
| Prometheus | Scrape endpoints on Connect, Flink, osslab | None |

---

## Testing Strategy

| Test Type | Scope | Files | Tools | Coverage Goal |
|-----------|-------|-------|-------|---------------|
| Unit | osslab functions, no containers | `tests/unit/*` | pytest | 80% of `libs/osslab` |
| Contract | Cross-repo schema drift, structural invariants | `tests/contracts/*` | pytest | 100% of pipelines |
| Integration | One pipeline + its compose profile | `tests/integration/*` | pytest + testcontainers/compose | Every pipeline |
| dbt | Model-level data quality | `warehouse/models/**/*.yml`, `warehouse/tests/*` | dbt test | All Silver/Gold models |
| E2E | Full spine incl. plane separation | `tests/e2e/test_spine.py` | pytest + compose | Happy path |

### Acceptance-test coverage map

| AT | Scenario | Covered by |
|----|----------|-----------|
| AT-001 | Batch happy path | `test_files_parquet.py::test_ingest_matches_source_count` |
| AT-002 | CDC insert | `test_cdc_postgres.py::test_insert_reaches_bronze` |
| AT-003 | CDC update → SCD2 | `test_cdc_postgres.py::test_update_creates_second_version` + `assert_scd2_no_overlap` |
| AT-004 | CDC delete → tombstone | `test_cdc_postgres.py::test_delete_removes_from_current_keeps_history` |
| AT-005 | **Plane separation** | `test_spine.py::test_realtime_works_with_airflow_stopped` |
| AT-006 | Federated query | `test_trino_federation.py` |
| AT-007 | Cross-system mart | **M2** — deferred with `cdc_sqlserver` |
| AT-008 | XLSX full refresh | **M4** — deferred with `files_xlsx` |
| AT-009 | Stale stream-file hazard | `test_files_parquet.py::test_stale_stream_files_not_double_counted` |
| AT-010 | Schema drift guard | `test_schema_matches_rcd_docs.py` |
| AT-011 | Structural guard | `test_no_dag_in_streaming_pipelines.py` |
| AT-012 | Compaction | `test_spine.py::test_compaction_reduces_file_count` |
| AT-013 | Connector recovery | `test_cdc_postgres.py::test_restart_no_duplicate_pks` |
| AT-014 | Non-`id` primary key | `test_files_parquet.py::test_web_sessions_keyed_on_session_id` |
| AT-015 | Licence audit | `ci.yml` job (`pip-licenses` + image label check) |
| AT-016 | Capture vs regenerate | `docs/RUNBOOK.md` + manual; no automated test (destructive) |

**M1 covers 14 of 16 acceptance tests.** AT-007 and AT-008 require M2/M4 sources and are explicitly deferred.

---

## Error Handling

| Error Type | Handling Strategy | Retry? |
|------------|-------------------|--------|
| Debezium connector `FAILED` | Prometheus alert; `register.sh` re-`PUT` converges on restart | No (alert) |
| Replication slot lag growth | Prometheus alert on `pg_replication_slots.confirmed_flush_lsn` delta | No (alert) |
| Flink job failure | Flink restart strategy + RocksDB checkpoint recovery; **never** re-submitted externally | Yes (Flink) |
| Kafka deserialization failure | Route to DLQ topic (`errors.deadletter.queue.topic.name`) | No (DLQ) |
| pyiceberg commit conflict | `table.refresh()` then retry, 3 attempts (Pattern 5) | Yes (3×) |
| Source file unreadable/corrupt | Fail the task, leave `_ingest_state` untouched so the file is retried | Yes (Airflow 2×) |
| Partial file write (mid-tick read) | Discovery keys on `(path, mtime, size)`; a changed file is re-read next run | Yes |
| dbt test failure | Fail the DAG; Gold keeps its last good state (Silver/Gold are rebuilt, not mutated) | No |
| Trino OOM on a Silver view | Materialise the offending `stg_` model as a table instead of a view | No (design fix) |
| `generate` run during capture | Documented failure mode in RUNBOOK; slot invalidated, requires connector re-snapshot | No (manual) |

---

## Configuration

| Config Key | Type | Default | Description |
|------------|------|---------|-------------|
| `COMPOSE_PROFILES` | string | `sources,lakehouse,batch` | Which layers start |
| `RCD_OUTPUT_DIR` | string | `../rcd-corp/output` | Where file sources are read from |
| `RCD_PROFILE` | string | `demo` | `demo` (~200k rows) or `standard` (~15M) |
| `MUTATE_INTERVAL` | int | `30` | Seconds between mutation ticks |
| `MUTATE_DELETE_RATE` | float | `0.01` | Fraction of mutations that become `DELETE` |
| `FLINK_CHECKPOINT_INTERVAL` | string | `30s` | Checkpoint cadence; also sets Bronze commit cadence |
| `FLINK_PARALLELISM` | int | `2` | Task slots per job |
| `BRONZE_TARGET_FILE_SIZE_MB` | int | `128` | Iceberg `write.target-file-size-bytes` |
| `MAINTENANCE_SNAPSHOT_RETENTION_DAYS` | int | `7` | `expire_snapshots` horizon |
| `LAKEHOUSE_BUCKET` | string | `lakehouse` | SeaweedFS bucket name |

---

## Security Considerations

- **Local-only lab.** No authentication on Trino, Superset, Flink, Kafka or Nessie. Every port binds to `127.0.0.1` in `compose.yaml`, never `0.0.0.0`, so nothing is reachable off-host.
- **Credentials via `.env`**, which is git-ignored; `.env.example` carries placeholders only. Connector secrets use Connect's `FileConfigProvider` rather than inline passwords, so credentials never appear in a `connector.json` committed to the repo.
- **Synthetic data only.** rcd-corp generates fictional people, so no real PII exists — but `customer_id` and the Mongo free-text collections are shaped like PII, and the mutator's `DELETE` path is framed as GDPR erasure. The lab therefore demonstrates erasure propagation without holding anything sensitive.
- **Replication user** should hold `REPLICATION` plus `SELECT` on the published tables only, not superuser.
- **No secret should reach Bronze.** Lineage columns carry file paths and LSNs, never connection strings.

---

## Observability

| Aspect | Implementation |
|--------|----------------|
| Logging | Structured JSON via `structlog` in `osslab` (matching rcd-corp's convention); container stdout |
| Metrics | Prometheus. Connect and Flink expose JMX→Prometheus; `osslab.observability` pushes ingest row counts, file counts and freshness gauges |
| Tracing | Out of scope for M1 — the OTel pipeline is an M3 *source*, not lab instrumentation |
| Alerting | `platform/3-streaming/alerts/streaming-rules.yml`: connector not `RUNNING` (1 m), consumer lag > 10k (5 m), checkpoint age > 3× interval |
| Dashboards | Grafana `pipeline-health` (connector/lag/checkpoint), `iceberg-files` (file count vs compaction) |
| Freshness | `osslab.observability` gauge `bronze_freshness_seconds{table}` from `max(_cdc_ts_ms)` vs now |

---

## Pipeline Architecture

### DAG Diagram

```text
ALWAYS-ON (no DAG — ADR-007)
  Debezium ──▶ Kafka ──▶ Flink ──▶ bronze.orders, bronze.customers, ...
                                        │ emits Asset("iceberg://bronze/<table>")

SCHEDULED
  files_parquet (@hourly)                 _platform/maintenance (@daily)
    discover ──▶ read ──▶ commit            optimize ──▶ expire ──▶ orphans
         │ emits Asset(...)                      (all tables, both planes)
         ▼
  _platform/warehouse  [schedule = Bronze assets]
    dbt build --select silver ──▶ dbt build --select gold ──▶ dbt test
```

### Partition Strategy

| Table | Partition Key | Granularity | Rationale |
|-------|-------------|-------------|-----------|
| `bronze.*` (CDC) | `days(_ingested_at)` | daily | KB Bronze contract: partition by ingestion date; aligns with `expire_snapshots` |
| `bronze.*` (files) | `days(_ingested_at)` | daily | Same contract; source files are flat (never Hive-partitioned upstream) |
| `silver.scd_*` | `days(valid_from)` | daily | Point-in-time queries filter on validity windows |
| `silver.core.fct_orders` | `days(date)` | daily | ~40k rows/day at `standard`; matches BI filters |
| `silver.core.dim_*` | none | — | Small; partitioning would create more metadata than it saves |
| `gold.*` | none | — | Pre-aggregated marts, scanned whole |

### Incremental Strategy

| Model | Strategy | Key Column | Lookback |
|-------|----------|------------|----------|
| `bronze.*` | append (Flink / pyiceberg, **not dbt**) | — | — |
| `silver.stg_*` | `view` at M1 | — | — |
| `silver.scd_*` | `incremental`, `unique_key=[pk, valid_from]` | `_cdc_lsn` | 7 days |
| `silver.core.fct_orders` | `incremental`, `merge` | `id` | 3 days |
| `silver.core.dim_*` | `table` (full refresh) | — | — |
| `gold.*` | `table` (full refresh) | — | — |

> `stg_` models are **views** at M1: always correct, zero state, and cheap at ≤2M rows. They scan the whole change log, so at `standard` scale they may need materialising as incremental tables — the trigger is a Silver build exceeding ~2 minutes. Recorded as the first expected tuning change.

### Schema Evolution Plan

| Change Type | Handling | Rollback |
|-------------|----------|----------|
| New source column | Debezium picks it up; Iceberg `ALTER TABLE ADD COLUMN` on Bronze; `schema.yml` updated or AT-010 fails | Drop column (Iceberg keeps older snapshots readable) |
| Type widening | Iceberg supports widening in place (int→long, float→double) | Time-travel to the prior snapshot |
| Type narrowing / rename | Not supported in place: add new column, dual-write in Silver, drop after verification | Keep the old column until the new one is proven |
| Column removal upstream | AT-010 fails first; mark deprecated in `schema.yml`, remove from Silver, then drop from Bronze | Re-add; historical snapshots retain data |
| New table in a source | `test_every_source_has_a_pipeline` fails until `pipeline.yml` lists it | — |

### Data Quality Gates

| Gate | Tool | Threshold | Action on Failure |
|------|------|-----------|-------------------|
| Null PK in Bronze | dbt `not_null` | 0 nulls | Block pipeline |
| Duplicate PK in `silver.stg_*` | dbt `unique` | 0 duplicates | Block pipeline |
| Orphan FK in `silver.core` | dbt `relationships` | 0 orphans | Block pipeline |
| SCD2 overlapping windows | `assert_scd2_no_overlap.sql` | 0 overlaps | Block pipeline |
| Bronze freshness | `dbt source freshness` | < 1 h (files), < 5 m (CDC) | Alert, continue |
| Row-count delta vs previous run | dbt test | < 50% variance | Alert, continue |
| Schema drift vs rcd-corp docs | `test_schema_matches_rcd_docs.py` | exact match on business columns | Fail CI |
| `bounced == (pages_viewed == 1)` | dbt test | 0 violations | Alert, continue |
| `utm_campaign` not joined to `campaigns.id` | dbt test (expect 0 matches enforced in review) | — | Documented trap, not auto-gated |

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-03 | design-agent | Initial M1 design from DEFINE v1.0. 7 ADRs, 115 manifest rows (~128 files), 17 agents matched, 7 code patterns. **Two DEFINE plans superseded:** Bronze is append-only (not upsert), and SCD2 uses window functions over the CDC log instead of `dbt snapshot` — so `warehouse/snapshots/` does not exist and AT-003's target becomes `silver.scd_orders`. |
| 1.2 | 2026-12-03 | design-agent | **Source-verification pass after `/kb-build` on the five ungrounded tool slots.** 12 claims this document had asserted from model memory were put to primary sources; 4 confirmed, 8 corrected. Added **ADR-008** (Iceberg v2, not v3 — experimental in Trino 484), **ADR-009** (Flink 2.3 + `catalog-impl`, not `catalog-type`), **ADR-010** (Apicurio 3.x version floor — the 2.x config was silently broken), **ADR-011** (Trino `catalog.type=rest`; M5 WAP via Nessie REST, not SQL). **ADR-001 survived** — Trino's `ALTER TABLE … EXECUTE optimize/expire_snapshots/remove_orphan_files` is confirmed, so Spark stays out. **ADR-005 survived** — pyiceberg commits to Nessie, with five configuration caveats. Further corrections: `fs.native-s3.enabled` → **`fs.s3.enabled`** (renamed Trino 481; `hive.s3.*` removed); `delete_mode`/`update_mode` **do not exist** in Trino; `table_type` is **not** a dbt-trino config; dbt `merge` **silently degrades** without `unique_key`; Trino 484 requires **Java 25**; cross-catalog joins **never push down** and MongoDB has no pushdown at all, so AT-006 asserts correctness not performance; ClickHouse `_error`/`_raw_message` need `kafka_handle_error_mode='stream'` and **no consumer-lag metric exists**. **Object store is now an open decision** — see the note below. Full evidence: `kb-research/DESIGN_CORRECTIONS.md`. |
| 1.3 | 2026-12-04 | breakdown | **Grounding pass during `/breakdown`**, verified against the live `../rcd-corp` tree rather than against this document. Six factual errors corrected. **`products` is keyed on `sku`**, not `id` (`docs/sources/postgres.md:108`) — a second exception to the convention the DEFINE said `web_sessions` was alone in breaking. **Three Trino dialect defects in Code Pattern 6:** `select * exclude (_rn)` is DuckDB/Snowflake syntax Trino lacks (→ `dbt_utils.star`); the SCD2 fingerprint `\|\|`-concatenated a `double` without casting (→ per-column `cast`); and `from_unixtime(_cdc_ts_ms / 1000)` integer-divided to whole seconds, making same-second updates share a `valid_from` (→ `/ 1e3`). **Two new ADRs:** **ADR-013** (CDC prerequisites are an ordered boot sequence — the sources have no primary keys, so `UPDATE`/`DELETE` is rejected until `REPLICA IDENTITY FULL` runs post-`generate`, and the publication must be `FOR ALL TABLES`) and **ADR-014** (the mutator advances one state per tick — `StateMachine.run()` defaults to `max_steps=20` and would jump straight to a terminal state, making AT-003 unreachable; only 4 of 6 machines apply in M1). **Manifest:** row 35 `flink-conf.yaml` → `config.yaml` (it contradicted ADR-009), row 115 9 → **14** ADRs, row 27 trimmed to `trino, seaweedfs`, rows 11/12/61 corrected, and **7 rows added** (116–122) for files the design required but never listed — SeaweedFS `s3.json`, Nessie `application.properties`, `prometheus.yml`, two Grafana dashboards, and the proposed Bronze asset watcher. 115 rows (~128 files) → **122 rows (~140 files)**. Diagram text `on MinIO` → `on SeaweedFS`. Stories: `.claude/sdd/board/OSS_LAKEHOUSE_LAB/`. |


### ⚠️ Open decision blocking Build: the object store

`/kb-build` found that **MinIO's licence is clean but the project is dead**, and these are two
separate facts:

- **Licence: PASS.** `minio/minio`'s LICENSE is **AGPL-3.0**, OSI-approved, over the whole tree.
  No relicensing to BUSL/SSPL ever happened.
- **Supply chain: FAIL.** The repository was **archived 2026-04-25** ("THIS REPOSITORY IS NO
  LONGER MAINTAINED"), the community edition is **source-only** with no pre-compiled releases,
  and the **official container images are gone** — Docker Hub 404, quay.io 401, `dl.min.io` 410.
  Community docs now redirect into the proprietary AIStor product.

**`docker compose up` therefore cannot pull a MinIO image**, which breaks the one-command-start
success criterion independently of licensing. AT-015 should assert **both** facts rather than one.

**RESOLVED 2026-12-04: the user chose SeaweedFS.** See **ADR-012**, whose gating condition —
atomic conditional writes — has since been verified in source at release tag 4.56. The DuckDB
evidence also firmed up: DuckDB's Iceberg catalogs documentation carries a **dedicated SeaweedFS
section** stating reads *and* writes work, including `CREATE TABLE`/`INSERT`/`DROP TABLE`.
Both object stores now have KB domains: `.claude/kb/seaweedfs/` (the lab's store) and
`.claude/kb/minio/` (the archived predecessor, kept as decision support — the
licence-is-clean-but-project-is-dead distinction is widely misreported).


---

## Next Step

**Ready for:** `/workflow:build` — it starts from `board.py next`, not from this manifest.

The M1 scope is broken down into 10 dependency-ordered stories on the board at
`.claude/sdd/board/OSS_LAKEHOUSE_LAB/`; `python3 .claude/skills/sdd-board/board.py check
OSS_LAKEHOUSE_LAB` passes and `next` returns **S01**. Five open-question defaults are flagged
inside the stories and are listed in the DEFINE's Open Questions — settle those before S07,
because Open Question #5 adds manifest rows 121–122.
