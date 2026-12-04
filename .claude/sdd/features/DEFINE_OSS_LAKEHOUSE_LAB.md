# DEFINE: OSS Lakehouse Lab

> A fully open-source local data platform that ingests RCD Corp's seven heterogeneous source systems — one pipeline per source — into a medallion Iceberg lakehouse serving BI marts, federated ad-hoc SQL, and a seconds-fresh operational dashboard.

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | OSS_LAKEHOUSE_LAB |
| **Date** | 2026-12-02 |
| **Author** | define-agent |
| **Status** | ✅ Complete (Designed) |
| **Clarity Score** | 14/15 |
| **Input** | `.claude/sdd/features/BRAINSTORM_OSS_LAKEHOUSE_LAB.md` (brainstorm_document) |

---

## Problem Statement

There is no runnable artefact that demonstrates an end-to-end open-source lakehouse — realtime CDC, batch file ingestion, medallion transformation and multi-pattern serving — against a realistically heterogeneous source landscape. Existing tutorials use one toy source and one engine, so they never exercise the problems that actually matter: joining systems of record that share no tables, handling CDC updates and deletes, keeping a seconds-fresh view alongside a historical lakehouse, or deciding which engine owns which job.

---

## Target Users

| User | Role | Pain Point |
|------|------|------------|
| Lorenzo (portfolio) | Data engineer presenting work publicly | No single public artefact proves end-to-end OSS lakehouse + streaming competence; reviewers won't invest hours standing up a stack |
| Lorenzo (practitioner) | Consultant/employee starting real projects | No reusable reference architecture to lift into client work; re-decides the same tool questions every engagement |
| Lorenzo (learner) | Engineer building operational depth | Flink checkpointing, Iceberg compaction and CDC update semantics cannot be learned by reading; needs a stack he can deliberately break |
| Students / team | People being taught the architecture | Medallion architecture is taught abstractly; no runnable stack shows each layer in isolation or explains why one engine can't serve every access pattern |
| Reviewer / recruiter | Evaluating the work in minutes | Cannot assess a data architecture that takes hours to boot or has no legible entry point |

> **Risk noted:** four of the five personas are the same person. Their goals demonstrably conflicted twice during Phase 0 (Spark-for-employability vs architectural honesty; supervisor-DAG convenience vs teaching correctness), and there is no external stakeholder to arbitrate. See Clarity Score Breakdown and A-013.

---

## Goals

| Priority | Goal | Milestone |
|----------|------|-----------|
| **MUST** | Seven pipelines, one per source system, each landing data in Iceberg Bronze | M1–M4 |
| **MUST** | Medallion Bronze/Silver/Gold on Iceberg **v2** over an S3-compatible store with a Nessie catalog | M1 |
| **MUST** | CDC emits `u` and `d` events, not only `c`, driven by a mutator service | M1 |
| **MUST** | Silver implements SCD Type 2 over CDC updates | M1 |
| **MUST** | The realtime path runs end to end with Airflow stopped — data plane separate from control plane | M1 |
| **MUST** | A single Trino query federates Iceberg Gold with at least one live source database | M1 |
| **MUST** | A Gold mart joins Postgres-sourced and SQL Server-sourced entities that share no upstream table | M2 |
| **MUST** | One documented command starts any single layer | M1 |
| **MUST** | Every component is OSI-approved open source | M1 |
| **SHOULD** | ClickHouse serves a realtime operational dashboard under 10 s behind source | M3 |
| **SHOULD** | Superset serves at least one BI dashboard from Gold marts | M1 |
| **SHOULD** | Iceberg small-file growth and its compaction are observable in Grafana | M3 |
| **SHOULD** | Streaming liveness, consumer lag and freshness alert from Prometheus rules | M3 |
| **SHOULD** | Contract tests fail on schema drift and on a `dag.py` appearing in a streaming pipeline | M1 |
| **SHOULD** | The full stack runs within 15 GB RAM at the `standard` profile (~15M rows) | M4 |
| **COULD** | Nessie write-audit-publish branching as a demonstrable pattern | M5 |
| **COULD** | Soda Core or Great Expectations quality gates beyond dbt tests | M5 |
| **COULD** | astronomer-cosmos rendering dbt models as individual Airflow tasks | M5 |
| **COULD** | KB domains authored for the five ungrounded tool slots | M5 |

**Priority Guide:** MUST = the lab fails as a reference architecture without it · SHOULD = important, workaround exists · COULD = cut first.

---

## Success Criteria

- [ ] **7/7** pipelines land data in Iceberg Bronze, one pipeline directory per source system
- [ ] **0** `dag.py` files exist under any `cdc_*` or `otel_*` pipeline directory, asserted by a contract test
- [ ] The realtime path ingests ≥1 row with the Airflow scheduler **stopped**, proving plane separation
- [ ] Debezium emits **≥1 `u` and ≥1 `d`** event per CDC source within 10 minutes of the mutator starting
- [ ] Silver SCD2 produces **≥2 versions** of ≥1 `orders` row, with **0** overlapping validity windows
- [ ] **1** Trino query returns rows joining Iceberg Gold to a live source DB in a single statement
- [ ] **1** Gold mart joins ≥1 Postgres-sourced and ≥1 SQL Server-sourced entity
- [ ] `make <layer>` boots each of **6** layers to healthy in **< 5 min** on the reference host
- [ ] **100%** of components carry an OSI-approved licence (zero Confluent Community License, zero BSL)
- [ ] ClickHouse realtime dashboard lag **< 10 s** p95, measured source-commit to dashboard-visible
- [ ] **≥1** Superset dashboard renders from Gold with **0** manual setup steps after boot
- [ ] Iceberg file count per Bronze table drops **≥50%** after a compaction run, visible in Grafana
- [ ] Full stack peak RSS **≤ 15 GB** at `standard` profile
- [ ] Contract test fails (non-zero exit) when a `schema.yml` column is renamed
- [ ] **0** orphan foreign keys in Silver `core` models, asserted by dbt tests

---

## Acceptance Tests

| ID | Scenario | Given | When | Then |
|----|----------|-------|------|------|
| AT-001 | Batch happy path | `lakehouse` + `batch` layers healthy, `output/parquet/web_sessions/` holds `data.parquet` | `files_parquet` DAG runs | `bronze.web_sessions` row count equals the source file's, keyed on `session_id` |
| AT-002 | CDC insert | `streaming` layer healthy, connector `RUNNING` | A row is inserted into `public.orders` | A `c` event reaches Kafka and `bronze.orders` gains that `id` within 60 s |
| AT-003 | CDC update → SCD2 | `bronze.orders` holds an order in a non-terminal status | Mutator advances it via `OrderLifecycle` | A `u` event lands, and `silver.scd_orders` holds 2 versions with non-overlapping `valid_from`/`valid_to`. (Target corrected from `snapshots.scd_orders` per DESIGN ADR-002 — there is no `snapshots/` directory.) |
| AT-004 | CDC delete → tombstone | A customer row exists in Bronze and Silver | Mutator issues a `DELETE` (erasure) | A `d` event + tombstone land, and the row is absent from Silver `core` while its SCD2 history is retained |
| AT-005 | **Plane separation** | Full stack healthy | Airflow scheduler and webserver are stopped, then a row is inserted into `public.orders` | The row still reaches `bronze.orders` and ClickHouse; only dbt and maintenance stop advancing |
| AT-006 | Federated query | `lakehouse` layer healthy, sources running | A single Trino statement joins `iceberg.gold.mart_revenue_daily` to `postgres.public.customers` | Rows return with no intermediate materialisation. **Asserts correctness, not performance** — Trino requires that "the tables in the join must be from the same catalog" for pushdown, so a cross-catalog join is *never* pushed down. MongoDB's connector documents no pushdown at all. |
| AT-007 | Cross-system mart | Bronze holds Postgres `orders` and SQL Server `transactions` | `mart_order_to_cash` is built | Rows reconcile orders to ledger transactions across two engines that share no upstream table |
| AT-008 | XLSX full refresh | `bronze.budgets` holds N rows from a prior run | rcd-corp rewrites `budgets.xlsx` and the DAG reruns | `bronze.budgets` holds the workbook's current row count exactly — **no duplicates** |
| AT-009 | Stale stream-file hazard | `output/parquet/` contains `stream_*.parquet` from a previous session | `rcd-data generate` runs, then `files_parquet` ingests | Ingestion row count matches the documented expectation, or the run fails loudly — it never silently double-counts |
| AT-010 | Schema drift guard | `pipelines/cdc_postgres/schema.yml` matches `rcd-corp/docs/sources/postgres.md` | A column is renamed in `schema.yml` | `tests/contracts/test_schema_matches_rcd_docs.py` fails with the offending column named |
| AT-011 | Structural guard | No `dag.py` under `pipelines/cdc_postgres/` | A `dag.py` is added there | `test_no_dag_in_streaming_pipelines.py` fails |
| AT-012 | Compaction | A Bronze table has >200 small files from streaming commits | `maintenance_dag` runs `optimize` | File count drops ≥50% with identical row count and queryable history |
| AT-013 | Connector recovery | Connector `RUNNING`, Flink checkpointing | Kafka Connect container is killed and restarted | Connector resumes from its stored offset; `bronze` gains no duplicate primary keys |
| AT-014 | Non-`id` primary key | `web_sessions` is the only table keyed on `session_id` | `files_parquet` ingests it | Bronze is keyed on `session_id`; the generic ingester does not assume `id` |
| AT-015 | Licence audit | All images and packages pinned | The licence audit runs | **Two assertions.** (a) **Licence:** zero Confluent Community License, BSL or SSPL components. (b) **Supply chain:** every component resolves to a *maintained* upstream with a pinned, pullable artifact. These can diverge — MinIO passes (a) on AGPL-3.0 and fails (b) (archived 2026-04-25, no official image). Honest scope note: Flink's `avro-confluent` format depends on `io.confluent:kafka-schema-registry-client`, which is **Apache-2.0** — so (a) passes, but the lab cannot claim "zero Confluent code". The real licence trap is Confluent's **Protobuf and JSON Schema** converters, which *are* Confluent Community License. |
| AT-016 | Capture vs regenerate | Connectors capturing `public.orders` | `rcd-data generate` is run (DROP + recreate) | The documented failure mode occurs and `RUNBOOK.md` states the recovery; data is never silently lost |

---

## Out of Scope

- **Reverse ETL / API serving from Gold** — explicitly deselected; no consumer needs it
- **Apache Spark in any form** — DuckDB covers sub-terabyte processing; three overlapping engines would damage the teaching goal
- **DuckLake in any form** — single-engine format, incompatible with Flink/Trino/ClickHouse reads
- **The `loadtest` profile** (200M+ rows) and its three chunked tables `app_logs`, `api_requests`, `machine_telemetry`
- **Data catalog / lineage tooling** — OpenMetadata, DataHub
- **Cloud deployment** — the lab is local-only; no Terraform, no managed services
- **Modifications to the `rcd-corp` repository** — it is consumed as a pip-installable generator
- **Authentication, multi-tenancy and network hardening** — single-user local lab
- **High availability** — single-node Kafka, Flink, Trino and ClickHouse throughout
- **Per-pipeline streaming supervisor DAGs** — replaced by init containers plus Prometheus rules
- **Hive-partitioned Bronze derived from source layout** — rcd-corp writes flat files; partitioning is the lab's own decision

---

## Constraints

| Type | Constraint | Impact |
|------|------------|--------|
| Licensing | OSI-approved licences only | Excludes Confluent Schema Registry (Confluent Community License) → Apicurio; forces a licence audit as an acceptance test |
| Resource | 16 threads, ~15 GB usable RAM, 247 GB disk | Rules out Spark; forces single-node dev configs and profile-gated layers rather than an all-at-once stack |
| Technical | Fixed tools: Kafka + Flink (realtime), Airflow + dbt (batch/transform) | Pre-decided in Phase 0; remaining slots chosen around them |
| Technical | `rcd-corp` repo must stay unmodified | oss-lab owns the source containers so CDC prerequisites (`wal_level`, SQL Agent, replica set) can be met at boot |
| Data | Sources are insert-only (`if_exists="append"`); state machines resolve to terminal states at generation time | A mutator service is mandatory or CDC, SCD2, MERGE and tombstones are all untestable |
| Data | **The sources carry no primary keys, indexes or foreign keys** — `docs/sources/postgres.md:32`: *"No indexes, primary keys or foreign keys are created — `to_sql` doesn't emit them"* | Postgres **rejects** `UPDATE`/`DELETE` on a published table until `REPLICA IDENTITY FULL` is set, and Debezium emits **null-keyed** records without `message.key.columns`. Forces an ordered CDC boot sequence (DESIGN ADR-013) |
| Data | rcd-corp's state machines run to a **terminal** state by default (`max_steps=20`) | The mutator must step them **once** per tick, or every row jumps straight to terminal and SCD2 records a single version (DESIGN ADR-014) |
| Data | `rcd-data generate` does `DROP` + recreate | Conflicts with active CDC capture; generator runs once then switches to `stream` |
| Data | `generate` does not clear `output/parquet/`; stale `stream_*.parquet` files persist and keep being read | Upstream calls this "the single most common source of confusing row counts"; batch ingestion needs offset tracking and a documented reset |
| Data | `web_sessions` has no timestamp column, only `date` | Event-time watermarking impossible for that table; freshness measured differently on the batch path |
| Product | Must serve four purposes at once: portfolio, reference architecture, learning, teaching | Conflicts are real and have already surfaced; teaching correctness has won both times and is the documented tie-breaker |

---

## Technical Context

| Aspect | Value | Notes |
|--------|-------|-------|
| **Deployment Location** | `oss-lab/` (greenfield). `platform/N-*/` by runtime layer; `pipelines/<source>/` by source; `libs/osslab/` all Python; `warehouse/` dbt; `services/mutator/` | Hybrid A+C layout selected in Phase 0; ~210 planned files, ~90 in M1 |
| **KB Domains** | `streaming`, `lakehouse`, `medallion`, `airflow`, `dbt`, `modern-stack`, `data-quality`, `data-modeling`, `postgresql`, `sql-server`, `python`, `testing`, `sql-patterns` | 13 domains apply |
| **KB Gaps** | **Trino, ClickHouse, MinIO, Nessie, Apicurio** — 5 of 14 tool slots ungrounded | Design must either author these or explicitly accept inventing patterns. Highest-leverage pre-Design work |
| **IaC Impact** | New: profile-gated `compose.yaml` + ~20 service configs + 3 custom images (Airflow, Connect, Flink) + 2 service images (mutator, generator) | No cloud IaC. Compose is the infrastructure definition |

---

## Data Contract

### Source Inventory

| Source | Type | Volume (demo → standard) | Freshness | Owner |
|--------|------|--------|-----------|-------|
| Postgres 16 "RCD Commerce Platform" | OLTP, 16 tables | ~50k → ~2M rows | continuous, 5-min stream tick | oss-lab (`platform/0-sources`) |
| SQL Server 2025 "RCD ERP" | OLTP, 9 tables | ~30k → ~1.5M rows | continuous | oss-lab |
| MongoDB 7 | Document, 13 collections | ~40k → ~2M docs | continuous | oss-lab |
| CSV vendor feeds | Flat file, 3 tables | 2.1 MB | per tick, append | rcd-corp generator |
| XLSX workbooks | Spreadsheet, 2 tables | 2.2 MB | per tick, **full rewrite** | rcd-corp generator |
| Parquet event streams | Columnar, 6 tables | 40 MB → ~4 GB | per tick, **new file per tick** | rcd-corp generator |
| OTel signals | Logs/traces/metrics, 6 | ~20k events/tick | continuous OTLP | oss-lab collector |

**Authoritative schemas:** `rcd-corp/docs/sources/*.md` (93 KB). Each `pipelines/*/schema.yml` is a transcription, guarded by AT-010.

### Schema Contract (representative — M1 tables)

`orders` (Postgres → `bronze.orders`, PK `id`, CDC upsert):

| Column | Type | Constraints | PII? |
|--------|------|-------------|------|
| `id` | uuid text | **PK**, NOT NULL | No |
| `customer_id` | uuid text | FK → `customers.id`, NOT NULL | Indirect |
| `store_id` | uuid text | FK → `stores.id`, NOT NULL | No |
| `channel` | text | enum: web \| mobile_app \| pos \| marketplace \| call_center | No |
| `marketplace` | text \| null | non-null **only** when `channel = 'marketplace'` | No |
| `status` | text | terminal `OrderLifecycle` state — **the column the mutator advances** | No |
| `subtotal` | float | 29 ≤ x ≤ 15,000 | No |
| `shipping` | float | 0 when `channel = 'pos'`, else 0–50 | No |
| `tax` | float | = 0.12 × `subtotal` | No |
| `total` | float | = `subtotal` + `shipping` + `tax` | No |
| `currency` | text | enum BRL \| MXN \| EUR \| USD — from **store** country, not customer | No |
| `promo_code` | text \| null | ~15% non-null | No |
| `created_at` | timestamp | business hours 09:00–18:00 on `date` | No |
| `date` | date | partition key candidate | No |

`web_sessions` (Parquet → `bronze.web_sessions`, PK **`session_id`**, append):

| Column | Type | Constraints | PII? |
|--------|------|-------------|------|
| `session_id` | uuid text | **PK — not `id`**; one of **two** tables breaking that convention — `products` is keyed on `sku` (`docs/sources/postgres.md:108`) | No |
| `customer_id` | uuid text \| null | FK → `customers.id`; **null for ~30%** (pre-login) | Indirect |
| `device` / `browser` / `os` | text | `os` drawn independently of `device`, so `iOS`+`desktop` occurs — **do not infer one from the other** | No |
| `utm_campaign` | text | `camp_01`–`camp_49` — **NOT** a `campaigns.id`; naive join returns nothing | No |
| `pages_viewed` | int | 1–24 | No |
| `duration_s` | int | 10–3,600 | No |
| `bounced` | bool | **derived**: exactly `pages_viewed == 1` | No |
| `date` | date | **no timestamp column exists** | No |

> **The two primary-key exceptions.** 15 of the 16 Postgres tables and 5 of the 6 Parquet tables
> are keyed on `id`. The exceptions are **`products` → `sku`** (`docs/sources/postgres.md:108`)
> and **`web_sessions` → `session_id`**. Both must be carried through `pipeline.yml`,
> `schema.yml`, Debezium's `message.key.columns` and the `stg_` models; a generic ingester that
> assumes `id` fails on both. AT-014 guards `web_sessions`; the `products` case lands with
> `dim_product` in M2.

### Freshness SLAs

| Layer | Target | Measurement |
|-------|--------|-------------|
| Bronze (CDC) | < 60 s from source commit | Debezium `ts_ms` vs Iceberg commit time |
| Bronze (batch files) | < 1 h from file appearance | File mtime vs Iceberg commit time |
| ClickHouse hot path | **< 10 s p95** from source commit | Source commit vs dashboard query time |
| Silver | Rebuilt on Bronze asset update | Asset-triggered DAG completion |
| Gold marts | < 15 min behind Silver | DAG completion timestamp |

### Completeness Metrics

- 100% of source primary keys present in Bronze within the layer SLA
- 0 null primary keys in any Bronze table
- 0 orphan foreign keys in Silver `core` models
- 0 overlapping SCD2 validity windows
- Bronze row counts reconcile to rcd-corp's documented per-table formulas, or the discrepancy is explained by the stale-`stream_*.parquet` hazard

### Lineage Requirements

- Table-level lineage source → Bronze → Silver → Gold, derivable from dbt's manifest plus `pipeline.yml`
- Every Bronze table traceable to exactly one source system, mirroring rcd-corp's `routing.py`
- Column-level lineage: **not required** for MVP (OpenLineage deferred with the catalog tooling)

---

## Assumptions

| ID | Assumption | If Wrong, Impact | Validated? |
|----|------------|------------------|------------|
| A-001 | Debezium's SQL Server connector works against `mssql/server:2025-latest`, Developer edition, with Agent enabled | M2 blocked; fallback is query-based incremental polling, losing delete capture | [ ] |
| A-002 | A single-node MongoDB replica set is sufficient for Debezium change streams | M2 Mongo pipeline blocked; fallback is batch extracts, losing realtime | [ ] |
| A-003 | `dbt-trino` writes Iceberg reliably for incremental models and snapshots at `standard` scale | Silver/Gold engine must change (dbt-duckdb + pyiceberg), altering the whole transform layer | [ ] |
| A-004 | Trino's Iceberg maintenance procedures (`optimize`, `expire_snapshots`, `remove_orphan_files`) are complete enough to replace Spark | Spark returns purely for table upkeep — the decision Phase 0 rejected | [ ] |
| A-005 | Flink 2.x Iceberg sink + Nessie catalog is a stable combination | Streaming Bronze path needs redesign; fallback is Flink → Kafka → batch commit | [ ] |
| A-006 | The full stack fits 15 GB RAM at `standard` profile | Profiles must be run in sequence rather than together, weakening the federation demo | [ ] |
| A-007 | A workable bridge exists for Flink-written Bronze to notify Airflow assets | Silver falls back to cron scheduling, loosening the Bronze→Silver coupling | [ ] |
| A-008 | Apicurio is drop-in compatible with Debezium's Avro converter | Falls back to Karapace, or to JSON-with-schema at a size cost | [x] **RESOLVED — confirmed with a version floor.** Apicurio **3.x only**: its 3.x serde defaults (`headers.enabled=false`, 4-byte id handler, `use-id=contentId`) emit the Confluent wire format, which Flink's `avro-confluent` requires. On 2.x the id goes into Kafka headers and Flink cannot deserialize; the 2.x remedy `as-confluent=true` was **removed** in 3.x. See ADR-010. |
| A-009 | ClickHouse's Kafka engine can consume Debezium/OTLP payloads without Flink preprocessing | Flink must transform before ClickHouse, adding a hop to the hot path | [ ] |
| A-010 | rcd-corp installs cleanly as a package into our generator image (ODBC 18 driver included) | Generator image needs more work; worst case rcd-corp's own image is reused as-is | [ ] |
| A-011 | Volume estimates (~2M Postgres rows at `standard`) are correct — derived from row-count formulas, not measured | Partitioning and compaction thresholds need retuning | [ ] |
| A-012 | pyiceberg commit throughput keeps up with per-tick batch volumes | File ingestion moves to Trino `INSERT` or DuckDB direct Iceberg writes | [ ] |
| A-013 | Teaching correctness remains the tie-breaker when the four purposes conflict | Scope decisions lose their arbiter; the lab drifts toward whichever purpose is loudest | [ ] |

---

## Clarity Score Breakdown

| Element | Score (0-3) | Notes |
|---------|-------------|-------|
| Problem | 3 | One specific sentence naming the gap and the four problems existing tutorials never exercise. Grounded in a real, inspected source landscape |
| Users | **2** | Five personas with distinct pain points, but **four are the same person**. Their goals conflicted twice in Phase 0 with no external arbiter; A-013 names the tie-breaker but it is self-imposed, not validated by a stakeholder |
| Goals | 3 | 19 goals, all MoSCoW-classified and milestone-mapped. MUST set is genuinely non-negotiable for a reference architecture |
| Success | 3 | 15 criteria, every one carrying a number, a count, or a binary assertion. Two were rewritten during Define to add thresholds (layer boot time, compaction ratio) |
| Scope | 3 | 11 explicit exclusions plus 18 documented YAGNI removals upstream. Two exclusions (DuckLake, Spark) are architecturally reasoned rather than merely deferred |
| **Total** | **14/15** | Above the 12/15 gate |

---

## Open Questions

Four carried from Phase 0, plus one raised during extraction. None blocked Design; **#5 blocks story S07** of the build. `/breakdown` added two more, listed after #5.

1. **`connector.json` literal vs templated** from `pipeline.yml` — the table list is duplicated between them. Current lean: literal, with AT-010 catching drift.
2. **`silver/stg/` model count** — one model per Bronze table is ~50 files at full scope. A codegen macro would collapse boilerplate at the cost of readability. Decide before M2 multiplies it. Current lean: **3 hand-written models in M1, no codegen** — the boilerplate only becomes a problem at M2's scale (story S07).
3. **Is `mart_order_to_cash` the flagship demo?** It is the model proving the Postgres/SQL Server split was worth simulating, and may warrant more than one file.
4. ~~**Five KB gaps** (Trino, ClickHouse, MinIO, Nessie, Apicurio)~~ — **RESOLVED.** Authored via `/kb-build` on 2026-12-04: 6 domains, 42 files (MinIO and SeaweedFS both, per ADR-012). All five slots are now source-verified, which is what revision 1.2's corrections came from.
5. **How Bronze asset updates reach Airflow** — Flink cannot emit Airflow assets natively. Watcher DAG polling Iceberg snapshots, an Airflow 3 asset watcher, or Flink calling the Airflow REST API? Determines how tightly Silver tracks streaming Bronze (A-007). **This is the one open question that blocks a story** — without an answer the warehouse DAG never fires. Current lean: a **watcher DAG polling Iceberg snapshot ids every 2 minutes**, keeping its last-seen state in `bronze._ingest_state` (manifest rows 121–122). An Airflow 3 asset watcher was not found to cover Iceberg snapshots in the documented API, and Flink calling the Airflow REST API puts orchestrator coupling in the data plane, which ADR-007 forbids. **Confirm before story S07.**

6. **Trino's S3 credential route** (raised by `/breakdown`) — the Nessie KB calls
   `iceberg.rest-catalog.vended-credentials-enabled=true` *"REQUIRED"* while also recording that
   credential vending is **off by default** on the Nessie server; enabling it on one side only
   breaks. Current lean: **static S3 keys on Trino, vending off on Nessie, the property
   omitted** — and if Trino then fails S3 access, enable vending on *both* sides together
   (story S03).
7. **Where consumer-group lag comes from** (raised by `/breakdown`) — the DESIGN's observability
   table says Connect and Flink JMX, but neither exposes Kafka **consumer-group** lag directly.
   Current lean: add **`kafka-exporter`** (Apache-2.0, so AT-015 still passes) and alert on
   `kafka_consumergroup_lag`; deriving it from Flink's `currentOffsets`/`committedOffsets` is
   possible but per-partition and fragile (story S08).

---

## Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.1 | 2026-12-03 | design-agent | Status → Complete (Designed). **Superseded by DESIGN ADR-002:** AT-003's target is `silver.scd_orders`, not `snapshots.scd_orders` — SCD2 is computed by window function over the Bronze CDC log rather than by `dbt snapshot`, because snapshot sampling would lose versions between runs. Behaviour asserted is unchanged. |
| 1.2 | 2026-12-03 | define-agent | Corrections from the `/kb-build` source-verification pass (see DESIGN revision 1.2 and ADR-008/009/010/011). Iceberg **v3 → v2**. **A-008 resolved** with an Apicurio 3.x version floor. **AT-006** now states that it asserts federation correctness, not pushdown performance. **AT-015** split into a licence assertion and a supply-chain assertion, because MinIO diverges on the two. |
| 1.3 | 2026-12-04 | breakdown | Corrections from the `/breakdown` grounding pass, verified against the live `../rcd-corp` tree. **Two PK exceptions, not one:** `products` is keyed on `sku` (`docs/sources/postgres.md:108`) alongside `web_sessions.session_id`; the claim that `web_sessions` was "the only table in the project breaking that convention" was wrong. **Two constraints added:** the sources carry **no primary keys, indexes or foreign keys** (`postgres.md:32`), which makes `REPLICA IDENTITY FULL` a precondition for `UPDATE`/`DELETE` rather than an optimisation and forces `message.key.columns` on the connector (DESIGN ADR-013); and rcd-corp's state machines run to a terminal state by default, so the mutator must step them once per tick or SCD2 records a single version (DESIGN ADR-014). **AT-003** target corrected in place to `silver.scd_orders` (the supersession was recorded in 1.1 but the table still said `snapshots.scd_orders`). **Open Question #4 resolved** — the five KB gaps were authored via `/kb-build` (6 domains, 42 files). **#5 is now blocking** story S07 with a proposed default; **#6 and #7 added** (Trino's S3 credential route; the source of consumer-group lag). Clarity score unchanged at 14/15. |
| 1.0 | 2026-12-02 | define-agent | Initial version from BRAINSTORM_OSS_LAKEHOUSE_LAB.md. Extracted 19 MoSCoW goals, 15 measurable success criteria, 16 acceptance tests, 13 assumptions. Grounded the schema contract in `rcd-corp/docs/sources/` — which corrected `orders` PK (`id`, not `order_id`) and surfaced the `web_sessions` `session_id` exception, the stale-`stream_*.parquet` hazard, and the missing `web_sessions` timestamp column. Clarity 14/15 |

---

## Next Step

**Ready for:** `/build .claude/sdd/features/DESIGN_OSS_LAKEHOUSE_LAB.md`

> Design complete: [DESIGN_OSS_LAKEHOUSE_LAB.md](./DESIGN_OSS_LAKEHOUSE_LAB.md)
