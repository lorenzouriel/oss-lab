# BRAINSTORM: OSS Lakehouse Lab

> Exploratory session to clarify intent and approach before requirements capture

## Metadata

| Attribute | Value |
|-----------|-------|
| **Feature** | OSS_LAKEHOUSE_LAB |
| **Date** | 2026-11-29 → 2026-11-30 |
| **Author** | brainstorm-agent |
| **Status** | ✅ Complete (Defined) |

---

## Initial Idea

**Raw Input:** "I want to create a lab using OpenSource tools only. The goal of this lab is to make a Realtime solution and a Lakehouse with Medallion Architecture. For real time: Kafka and Flink. For batch and transformation: Airflow and dbt. Let's discuss and evaluate the market winners for the other parts and other tools like DW and processing engine. Our data is rcd-corp. I want a pipeline for each source, batch for the files, realtime for logs and postgresql/sql server CDC."

**Context Gathered:**

- `oss-lab` is greenfield — contains only `.claude/` (33 KB domains, 70+ agents, SDD workflow scaffolding). No source code, no git repository, no `CLAUDE.md`.
- `rcd-corp` is a mature synthetic-data generator (52 tables across 10 business domains) that deliberately simulates a **heterogeneous source landscape** via `--sink native` per-table routing (`rcd_data/routing.py` is the single source of truth, guarded by a unit test).
- The source split is **7 destinations, not the 3 the raw input assumed**: Postgres (16 tables), SQL Server (9), MongoDB (13), CSV (3), XLSX (2), Parquet (6), OTel→Loki/Tempo/Prometheus (6).
- `rcd-corp/foundation/lakehouse-architecture.md` already exists as a **design-only** document that explicitly defers the compute-engine decision: *"No compute engine (DuckDB / dbt / Spark) has been chosen yet — that's an open decision."* This brainstorm closes that decision.
- `rcd-corp/docs/sources/` holds 93 KB of per-source specification (schemas, distributions, backfill windows, streaming cadence) — strong ground truth for Bronze ingestion.
- Postgres and SQL Server share **zero tables by design** — a split by system of record, not a mirror. Cross-engine joins are therefore a genuine Silver-layer responsibility, not a contrived exercise.
- Host capacity: 16 threads, 30 GB RAM (~15 GB free), 247 GB free disk, Docker 29.2.1 + Compose v5.7.0. No containers currently running.

**Technical Context Observed (for Define):**

| Aspect | Observation | Implication |
|--------|-------------|-------------|
| Likely Location | `oss-lab/` root (greenfield). Structure settled during this session: `platform/` by runtime layer, `pipelines/` by source, `libs/osslab/` for all Python, `warehouse/` for dbt | ~210 planned files, ~90 in M1. See Proposed Repository Structure below |
| Relevant KB Domains | `streaming`, `lakehouse`, `medallion`, `airflow`, `dbt`, `modern-stack`, `data-quality`, `data-modeling`, `postgresql`, `sql-server`, `python`, `testing`, `sql-patterns` | 13 domains bear directly on this build |
| IaC Patterns | None existing. `rcd-corp` uses a single `docker-compose.yml` with a `run` profile | Adopt **profile-gated `compose.yaml`** (`sources`/`lakehouse`/`batch`/`streaming`/`serving`/`quality`) mapped 1:1 onto `platform/N-*/` directories |
| KB Gaps Identified | No KB domain covers **Trino**, **ClickHouse**, **MinIO**, **Nessie** or **Apicurio** — 5 of 14 tool slots ungrounded | Candidate `/create-kb` work before or during Phase 3 |

---

## Discovery Questions & Answers

| # | Question | Answer | Impact |
|---|----------|--------|--------|
| 1 | What is this lab primarily for? | **All four** — portfolio, reusable reference architecture, hands-on learning, teaching material | Forces three constraints on every choice: market-standard tool, single-node dev config, real engine (no simulation). Resolves the laptop-vs-cluster tension via **profile-gated layers** |
| 2 | Who or what reads the Gold layer? | BI dashboards + ad-hoc federated SQL + realtime operational dashboard (**not** reverse ETL/API) | Makes **Trino mandatory** (federation). Proves one engine is insufficient → **two serving engines** |
| 3 | Sources are insert-only — how do we make CDC real? | **Add a mutator service to oss-lab** | `rcd-corp` stays a pure, untouched source. CDC becomes fully exercisable: `u`/`d` events, SCD2, MERGE, tombstones |
| 4 | Which profile should the lab target? | **`demo` for build, `standard` for demo** | Fast iteration at ~200k rows; validate at ~15M. `loadtest` (200M+) excluded |
| 5 | Does the Approach A shape look right, and which way on Spark? | **Approach A, but DuckDB + DuckLake instead of Spark** | DuckDB adopted as processing engine. DuckLake flagged as incompatible with three locked requirements |
| 6 | What role should DuckLake play, given it cannot be the lakehouse format? | **Drop DuckLake entirely** | DuckDB stays as engine; one fewer format and concept to explain |
| 7 | Where should the MVP line sit? | **Vertical slice: 1 batch + 1 CDC** | M1 proves the full spine with fewest parts; later pipelines repeat a proven pattern |
| 8 | What will the repo layout be? | Initial proposal: `pipelines/` by source + `docker/` by service | Surfaced the Airflow DAG-discovery tension and the `files_*` duplication risk |
| 9 | What other layout structures are possible? | Six axes evaluated (by source, by medallion layer, by runtime layer, numbered stages, monorepo apps/libs, data mesh) → **user selected hybrid A + C** | `platform/` ordered **by layer** (so compose profiles and the teaching sequence are visible in the tree) + `pipelines/` ordered **by source** |
| 10 | How will the DAGs and code be organized? | **Thin `dag.py` (3 lines) + fat `libs/osslab` package**; per-pipeline difference expressed in `pipeline.yml`, not code | Solves three problems at once: Airflow parses a handful of tiny files, `files_*` logic is deduplicated, imports resolve without `sys.path` hacks |
| 11 | *"The real time will be via DAGs? Why?"* | **No.** Realtime data never passes through Airflow. User challenge exposed that the proposed per-pipeline "supervisor DAG" was mostly wrong | **Corrected the design.** CDC/OTel directories get no `dag.py`; connector registration and Flink submission move to init containers; liveness and lag move to Prometheus. Only Iceberg maintenance stays in Airflow, and lakehouse-wide rather than per-pipeline |

**Minimum Questions:** 3 — **10 asked**

---

## Sample Data Inventory

| Type | Location | Count | Notes |
|------|----------|-------|-------|
| Input files (Parquet) | `rcd-corp/output/parquet/` | 6 tables / 40 MB | `ab_test_exposures`, `campaign_events`, `email_events`, `inventory_snapshots`, `shopping_cart_events`, `web_sessions`. `demo` profile, already generated |
| Input files (CSV) | `rcd-corp/output/csv/` | 3 files / 2.1 MB | `fx_rates.csv`, `recruitment_pipeline.csv`, `training_records.csv` |
| Input files (XLSX) | `rcd-corp/output/xlsx/` | 2 files / 2.2 MB | `budgets.xlsx`, `social_ad_spend.xlsx` |
| Database sources | Postgres / SQL Server / MongoDB | 0 rows | **Not running, no data.** oss-lab will own these containers (CDC-enabled) and run the generator against them |
| OTel sources | Loki / Tempo / Prometheus | 0 | Not running. oss-lab runs its own collector with a `kafka` exporter added |
| Ground truth (schemas) | `rcd-corp/docs/sources/*.md` | 7 docs / 93 KB | Per-table schemas, row-count formulas, streaming cadence, write semantics |
| Ground truth (business) | `rcd-corp/foundation/data-dictionary/` | 10 domain docs | Column-level business meaning per domain |
| Ground truth (ERD) | `rcd-corp/docs/erd.html` | 1 | Cross-table relationships |
| Related code (routing) | `rcd-corp/rcd_data/routing.py` | 1 | Authoritative table→destination map; drives the pipeline inventory |
| Related code (lifecycles) | `rcd-corp/rcd_data/utils/state_machines.py` | 6 classes | `OrderLifecycle`, `TicketLifecycle`, `ShipmentTracking`, `LeadPipeline`, `RecruitmentFunnel`, `ProductionRunStatus` — calibrated transitions + crisis overrides |
| Prior design | `rcd-corp/foundation/lakehouse-architecture.md` | 1 | Medallion sketch with deferred engine decision |

**How samples will be used:**

- `docs/sources/*.md` as the authoritative schema contract behind every `pipelines/*/schema.yml` — avoids inferring schemas from data.
- `state_machines.py` imported by `libs/osslab/mutate/lifecycles.py` to generate realistic `UPDATE` sequences.
- `routing.py` as the generator of the pipeline inventory — a table added upstream without a route fails rcd-corp's build, so the lab's source list cannot silently drift.
- Existing Parquet output as the M1 batch fixture (already on disk, zero setup).
- `foundation/data-dictionary/` as business-meaning input for Gold mart naming and metric definitions.

---

## Approaches Explored

### Approach A: Streaming-first lakehouse, DuckDB as processing engine ⭐ Recommended → **SELECTED (modified)**

**Description:** Flink writes Iceberg directly for the stream path. Airflow orchestrates DuckDB for file Bronze extraction, with pyiceberg performing the Iceberg commit. `dbt-trino` builds Silver→Gold. Trino federates and serves BI via Superset. ClickHouse serves the realtime dashboard via Grafana. Nessie as the Iceberg catalog on MinIO. A mutator service drives `UPDATE`/`DELETE` against Postgres and SQL Server to make CDC meaningful.

**Pros:**

- Every tool has exactly one job — the easiest shape to teach and defend.
- ~12 containers in the core stack; fits comfortably in 15 GB.
- `dbt-trino` is a real, widely deployed pattern rather than a lab-only contrivance.
- Trino's Iceberg connector covers maintenance properly (`optimize`, `expire_snapshots`, `remove_orphan_files`), so no engine is needed purely for upkeep.
- DuckDB is the only component in the stack able to read **XLSX**, which Trino cannot — so it is necessary, not merely lighter.

**Cons:**

- No Spark exposure from this lab (deliberate decision, not oversight).
- Trino `MERGE` at `standard` scale is slower than Spark would be.
- Heavy backfills less comfortable than on a distributed engine.

**Why Recommended:** It is the architecturally honest answer. Adding Spark would create three engines with overlapping claims on the same work, and "when do I use which?" is the hardest thing to teach well. DuckDB covers the sub-terabyte processing need Spark would have served, at a fraction of the footprint.

**Modification accepted during exploration:** the user proposed DuckDB in place of the optional Spark profile — adopted in full, since KB `modern-stack/concepts/duckdb.md` (0.90) states DuckDB *"replaces Spark for many sub-terabyte analytical workloads"* and the lab tops out at ~15M rows.

---

### Approach B: Full stack with Spark as a first-class engine

**Description:** As Approach A, but Spark handles file Bronze, heavy Silver `MERGE`, and backfills. `dbt-spark` for Silver, `dbt-trino` for Gold.

**Pros:** Spark is the most employable engine in data engineering; comfortable at `loadtest` scale; Iceberg's stored-procedure surface remains richest in Spark.

**Cons:** +3–4 containers against a 15 GB budget; three engines with overlapping responsibilities; materially harder to teach and reproduce.

**Why not recommended:** Spark would be added for résumé reasons rather than architectural ones, at real cost to the teaching and reproducibility goals.

---

### Approach C: Lean single-node (DuckDB + DuckLake)

**Description:** DuckDB with `dbt-duckdb` over DuckLake; no Trino, no Spark, no ClickHouse.

**Pros:** Tiny footprint, very fast at `demo` scale, trivially reproducible.

**Cons:** **Fails the federation requirement** — SQL Server and MongoDB federation is weak to absent; no real cluster to operate; not a credible enterprise reference architecture.

**Why not recommended:** It contradicts a requirement confirmed in discovery question 2.

---

### Tool evaluation — "market winners" per slot

| Slot | Selected | Rationale | Confidence | Evidence |
|---|---|---|---|---|
| Table format | **Apache Iceberg v2** ~~v3~~ | KB rates Iceberg the outright format winner; the only format all engines here read natively. **Corrected at Design revision 1.2:** Trino 484 marks format **v3 experimental** and defaults to v2, and Flink/pyiceberg v3 write support is unverified — see ADR-008 | 0.95 | KB `lakehouse/quick-reference.md`; Trino 484 Iceberg connector docs |
| Catalog | **Nessie** | Exposes an Iceberg REST endpoint *and* adds git-like branching, enabling write-audit-publish. Polaris is a one-line swap for the standards-body answer | 0.85 | KB `lakehouse/concepts/catalog-wars.md` |
| Object store | **MinIO** | De facto OSS S3 API. Caveat: features stripped from the Community build in 2025; Garage/SeaweedFS are escape hatches | 0.85 | KB `lakehouse/patterns/catalog-setup.md` |
| CDC | **Debezium 3.x** | No credible OSS alternative; has Postgres, SQL Server *and* MongoDB connectors | 0.95 | KB `streaming/patterns/cdc-patterns.md` |
| Event bus | **Apache Kafka 4.0** | User-specified. 4.0 is KRaft-only — no ZooKeeper container | 0.95 | KB `streaming/concepts/kafka-fundamentals.md` |
| Schema registry | **Apicurio Registry** | **Confluent Schema Registry is not open source** (Confluent Community License). Apicurio and Karapace are the Apache-2.0 options speaking the same API | 0.80 | License analysis; no KB coverage |
| Stream processing | **Apache Flink 2.x** | User-specified. Flink SQL + Iceberg sink covers the streaming Bronze path | 0.95 | KB `streaming/concepts/flink-architecture.md` |
| Batch processing | **DuckDB** | Replaces Spark sub-terabyte; the only engine here that reads XLSX | 0.90 | KB `modern-stack/concepts/duckdb.md` |
| Orchestration | **Airflow 3.x** | User-specified; asset-aware scheduling wires ingestion → transformation | 0.95 | KB `airflow/concepts/dag-design.md` |
| Transformation | **dbt (dbt-trino)** | User-specified; dbt-trino writes Iceberg reliably | 0.90 | KB `dbt/`, `lakehouse/patterns/iceberg-operations.md` |
| Query engine / DW | **Trino** | Forced by the federation requirement — one query across Iceberg + live Postgres + SQL Server + Mongo | 0.95 | Requirement-driven; no KB domain yet |
| Realtime serving | **ClickHouse** | Market winner for realtime OLAP. Clean role split against Flink, unlike RisingWave which overlaps it | 0.85 | KB `lakehouse/concepts/iceberg-v3.md`; no KB domain yet |
| BI | **Apache Superset** | Apache-licensed, first-class Trino *and* ClickHouse drivers; Metabase OSS weaker on multi-source | 0.85 | No KB coverage |
| Ops dashboards | **Grafana** | Already shipped by rcd-corp; ClickHouse plugin covers the realtime ops view | 0.90 | `rcd-corp/docker/grafana-datasources.yaml` |

---

## Repository Layout — Approaches Explored

Six organizing axes were evaluated. Each optimizes a different one of the four stated purposes.

| Option | Axis | Portfolio | Reference arch | Learning | Teaching | Fights a tool? |
|---|---|---|---|---|---|---|
| **A** | By source (`pipelines/cdc_postgres/`) | ●●● | ●●● | ●● | ●●● | Airflow DAG discovery (minor) |
| **B** | By medallion layer (`bronze/ silver/ gold/`) | ●●● | ●● | ●● | ●●● | **dbt — needs Mesh or awkward nesting** |
| **C** | By runtime layer (`layers/3-streaming/`) | ●● | ●● | ●●● | ●●● | no |
| **D** | Numbered tutorial stages (`05-streaming/`) | ●●● | ● | ●● | ●●● | configs collapse into `shared/` |
| **E** | Monorepo (`platform/ apps/ libs/`) | ●● | ●●● | ●● | ● | no |
| **F** | Data mesh (`domains/sales/`) | ●● | ●● | ● | ●● | ingestion doesn't align to domains |

**Selected: hybrid A + C.** The two axes answer different questions and do not collide — layers answer *"how do I run just the streaming part?"*, pipelines answer *"how does SQL Server reach Bronze?"* Using one axis for platform configuration and the other for data flows satisfies both. Option E's deduplication insight is preserved via the thin-DAG/fat-package decision; Option D is preserved as `docs/TEACHING.md` rather than as directory names.

---

## Proposed Repository Structure

```text
oss-lab/
├── README.md                             # portfolio front door
├── Makefile                              # make sources|lakehouse|batch|streaming|serving|all
├── compose.yaml                          # profiles map 1:1 onto platform/N-*/
├── .env.example  .gitignore  .dockerignore  LICENSE
├── pyproject.toml  uv.lock               # workspace root: ruff, pytest, mypy
├── .github/workflows/{ci.yml,compose-smoke.yml}
│
├── platform/                             # ── BY RUNTIME LAYER
│   ├── 0-sources/                        # oss-lab owns these; CDC enabled at first boot
│   │   ├── postgres/init/{01_publication.sql,02_replica_identity.sql}
│   │   ├── sqlserver/init/{01_create_db,02_enable_cdc_db,03_enable_cdc_tables}.sql
│   │   ├── mongodb/init/01_replset_init.js
│   │   ├── otel-collector/config.yaml    # rcd-corp's config + a kafka exporter
│   │   └── generator/{Dockerfile,entrypoint.sh}   # installs rcd-data, generate→stream
│   ├── 1-lakehouse/
│   │   ├── minio/bootstrap.sh
│   │   ├── nessie/README.md
│   │   ├── trino/etc/{config,jvm,node,log}.properties
│   │   ├── trino/etc/catalog/{iceberg,postgres,sqlserver,mongodb,clickhouse}.properties
│   │   └── iceberg/bootstrap.sql         # CREATE SCHEMA bronze, silver, gold
│   ├── 2-batch/airflow/{Dockerfile,requirements.txt,airflow.cfg,connections.yaml}
│   ├── 3-streaming/                      # always-on data plane. no orchestrator.
│   │   ├── kafka/{README.md,topics.sh}
│   │   ├── apicurio/README.md
│   │   ├── connect/{Dockerfile,connect-distributed.properties}
│   │   ├── connect/register.sh           # one-shot init: PUT every connector.json
│   │   ├── flink/{Dockerfile,conf/flink-conf.yaml,conf/log4j-console.properties}
│   │   ├── flink/submit.sh               # one-shot init: submit every flink/*.sql
│   │   └── alerts/streaming-rules.yml    # Prometheus: connector down, lag, no checkpoint
│   ├── 4-serving/
│   │   ├── clickhouse/{config.d/,users.d/,init/{01_kafka_engines,02_mergetree,03_materialized}.sql}
│   │   ├── superset/{Dockerfile,superset_config.py,bootstrap/{databases.yaml,dashboards/}}
│   │   └── grafana/{provisioning/,dashboards/{realtime-ops,pipeline-health,iceberg-files}.json}
│   └── 5-quality/soda/{configuration.yml,checks/}            # M5
│
├── pipelines/                            # ── BY SOURCE. Airflow dags_folder.
│   ├── README.md                         #    5 .py files: 3 batch + 2 platform.
│   │                                     #    streaming dirs have NO dag.py — by design
│   ├── cdc_postgres/                     # declarative, always-on. no dag.py.
│   │   ├── README.md                     #   "this pipeline has no DAG — here's why"
│   │   ├── pipeline.yml  schema.yml
│   │   ├── connector.json                #   applied by connect/register.sh at startup
│   │   └── flink/{01_sources.sql,02_bronze.sql}   # submitted by flink/submit.sh
│   ├── cdc_sqlserver/                    # identical shape, 9 tables
│   ├── cdc_mongodb/                      # identical shape, 13 collections
│   ├── otel_signals/                     # identical shape + flink/03_clickhouse.sql
│   ├── files_parquet/                    # scheduled → HAS dag.py (3 lines)
│   │   └── README.md  pipeline.yml  schema.yml  dag.py
│   ├── files_csv/                        #   (no ingest.py — logic lives in osslab)
│   ├── files_xlsx/                       #   discovery: full_refresh
│   └── _platform/                        # cross-cutting, not a source
│       ├── maintenance_dag.py            #   Iceberg optimize/expire/orphans, all tables
│       └── warehouse_dag.py              #   dbt silver→gold, asset-triggered
│
├── libs/osslab/                          # ── ALL real Python lives here
│   ├── pyproject.toml  README.md
│   └── src/osslab/
│       ├── config.py  contracts.py  observability.py
│       ├── dags/{files,warehouse,maintenance,assets}.py   # no cdc.py — see below
│       ├── ingest/{duck,discover,iceberg}.py
│       ├── connect/client.py             # Kafka Connect REST
│       ├── flink/client.py               # SQL Gateway submit + checkpoint health
│       ├── lakehouse/{catalog,maintenance,branches}.py
│       └── mutate/{lifecycles,runner}.py
│
├── services/mutator/{Dockerfile,entrypoint.sh,README.md}
│
├── warehouse/                            # ── dbt-trino, cross-source by nature
│   ├── dbt_project.yml  profiles.yml  packages.yml  README.md
│   ├── models/sources/bronze_{postgres,sqlserver,mongodb,files,otel}.yml
│   ├── models/silver/stg/stg_{pg,mssql,mongo,files}__*.sql     # 1:1 per bronze table
│   ├── models/silver/core/{dim_customer,dim_product,dim_employee,
│   │                       fct_orders,fct_transactions,fct_production_runs}.sql
│   ├── models/gold/{sales,finance,manufacturing,support,social,cross_system}/
│   ├── snapshots/scd_{customers,orders,tickets}.sql            # SCD2 over CDC
│   ├── macros/{cdc_latest,iceberg_table,generate_schema_name}.sql
│   └── tests/{assert_no_orphan_order_items,assert_scd2_no_overlap}.sql
│
├── tests/
│   ├── unit/{test_discover,test_duck_readers,test_pipeline_spec,test_lifecycles}.py
│   ├── contracts/{test_schema_matches_rcd_docs,test_every_source_has_a_pipeline,
│   │               test_no_dag_in_streaming_pipelines}.py
│   ├── integration/{test_cdc_postgres,test_files_parquet,test_trino_federation}.py
│   └── e2e/test_spine.py                 # mutate → CDC → bronze → SCD2 → gold
│
└── docs/
    ├── ARCHITECTURE.md  RUNBOOK.md  TEACHING.md  TOOL_EVALUATION.md
    ├── decisions/001..008-*.md           # ADRs, incl. 008-no-supervisor-dag.md
    └── diagrams/
```

### Control plane vs data plane — realtime is NOT orchestrated

The realtime path never passes through Airflow. The data plane is started by the compose profile and runs continuously:

```text
Postgres WAL → Debezium → Kafka → Flink → Iceberg / ClickHouse
```

All of it functions with Airflow stopped or absent. Consequently **CDC and OTel pipeline directories contain no `dag.py`**, and that absence is deliberate teaching signal: a reader diffing `cdc_postgres/` against `files_parquet/` sees the architecture directly — one is declarative and always-on, the other is scheduled.

Ownership of each streaming concern:

| Concern | Owner | Why not Airflow |
|---|---|---|
| Register Debezium connector | `connect/register.sh` init container | One-time idempotent `PUT` at startup; there is nothing to schedule |
| Submit Flink job | `flink/submit.sh` init container | Flink's own restart strategy and checkpoint recovery handle failure; an Airflow re-submit *fights* that recovery |
| Connector / job liveness | Prometheus + Alertmanager | Second-resolution and continuous; hourly DAG polling is strictly worse |
| Freshness / consumer lag | Prometheus rules (`alerts/streaming-rules.yml`) | Same argument — continuous beats scheduled |
| **Iceberg maintenance** | **Airflow** (`_platform/maintenance_dag.py`) | Genuinely a scheduled batch job, and lakehouse-wide rather than per-pipeline |

An hourly DAG asserting that a stream is healthy teaches that streaming needs orchestration. It does not: streaming needs **supervision by the runtime** (restart policies, checkpoints, consumer-group offsets) and **alerting by the monitoring stack**. Putting Airflow in that loop is the most common conceptual error about streaming orchestration, and encoding it in the repository structure would have taught it by default.

### What Airflow does own

Three things, all genuinely scheduled or event-driven:

1. **File ingestion** — `files_{parquet,csv,xlsx}/dag.py`, three lines each.
2. **dbt Silver→Gold** — `_platform/warehouse_dag.py`, asset-triggered.
3. **Iceberg maintenance** — `_platform/maintenance_dag.py`, daily `optimize` / `expire_snapshots` / `remove_orphan_files` across every table regardless of how it was written. Streaming commits create the small-file problem by design, so this is one of the lab's better demos rather than mere hygiene.

### Thin `dag.py`, fat package

All logic lives in `libs/osslab`; a batch pipeline directory holds only its specification.

```python
# pipelines/files_parquet/dag.py  — and files_csv, files_xlsx, identically
from pathlib import Path
from osslab.dags import build_file_dag

dag = build_file_dag(spec_dir=Path(__file__).parent)
```

Consequences:

- `pipelines/` contains **5 `.py` files** — 3 batch pipelines + 2 platform DAGs. Airflow parses them in milliseconds; `.sql`/`.yml`/`.md`/`.json` are invisible to the DAG processor, so no `.airflowignore` is needed.
- `osslab` is `pip install -e`'d into the Airflow image, so imports resolve without `sys.path` manipulation and the same import works in tests outside Airflow.
- The three `files_*` pipelines share one implementation parameterized by `pipeline.yml` — Option E's deduplication without losing Option A's visible-pipeline structure.
- `files_xlsx` differs from `files_parquet` by one line (`discovery: full_refresh`), which is the entire reason XLSX needs separate handling — visible rather than buried in a branch.
- `tests/contracts/test_no_dag_in_streaming_pipelines.py` asserts no `dag.py` exists under any `cdc_*`/`otel_*` directory, so the control-plane boundary cannot erode.

Ingestion and transformation are joined by Airflow 3.x assets rather than by one DAG referencing another: `warehouse_dag.py` is `schedule=[Asset("iceberg://bronze/<table>"), ...]`, so Silver rebuilds when Bronze actually changes instead of on a guessed cron. This works precisely *because* Airflow sits outside the streaming path and merely observes that Bronze moved. Note that **Flink cannot emit Airflow assets natively** — the bridge (a watcher polling Iceberg snapshot metadata, versus Flink calling the Airflow API) is an open Phase 2 decision.

### Milestone → directory mapping

| Milestone | Directories touched |
|---|---|
| **M1 (MVP)** | `platform/{0-sources,1-lakehouse,2-batch,3-streaming}`, `pipelines/{files_parquet,cdc_postgres}`, most of `libs/osslab`, `services/mutator`, `warehouse/` (silver+gold slice), `tests/{unit,contracts}` |
| M2 | `pipelines/{cdc_sqlserver,cdc_mongodb}` + their `stg` models |
| M3 | `pipelines/otel_signals`, `platform/4-serving/{clickhouse,grafana}` |
| M4 | `pipelines/{files_csv,files_xlsx}` |
| M5 | `platform/5-quality`, `libs/osslab/lakehouse/branches.py`, Cosmos upgrade |

**Scale estimate:** ~210 planned files — ~45 Python, ~40 SQL, ~30 YAML/properties, ~25 Markdown, remainder Dockerfiles/JSON/shell. ~90 land in M1.

---

## Data Engineering Context

### Source Systems

| Source | Type | Volume (demo → standard) | Freshness | Ingestion Mode |
|--------|------|-----------------|-------------------|---|
| Postgres 16 "RCD Commerce Platform" | OLTP, 16 tables | ~50k → ~2M rows | continuous (`stream` every 5 min) | CDC realtime |
| SQL Server 2025 "RCD ERP" | OLTP, 9 tables | ~30k → ~1.5M rows | continuous | CDC realtime |
| MongoDB 7 | Document, 13 collections | ~40k → ~2M docs | continuous | CDC realtime |
| CSV vendor feeds | Flat file, 3 tables | 2.1 MB | per tick, append | Batch incremental |
| XLSX workbooks | Spreadsheet, 2 tables | 2.2 MB | per tick, **full rewrite** | Batch full-refresh |
| Parquet event streams | Columnar, 6 tables | 40 MB → ~4 GB | per tick, **new file** | Batch incremental |
| OTel signals | Logs/traces/metrics, 6 | ~20k events/tick | continuous OTLP | Realtime |

### Data Flow Sketch

```text
rcd-corp generator (installed as a package; repo unmodified)
  ↓ writes into source systems that oss-lab owns and configures
  Postgres ─┐
  SQLServer ─┼─> Debezium ─┐
  MongoDB  ─┘              ├─> Kafka 4.0 ──┬─> Flink 2.x ──> Iceberg bronze
  OTel SDK ──> Collector ──┘  (+ Apicurio) └─> ClickHouse (realtime serving)
  CSV/XLSX/Parquet ──> Airflow + DuckDB ──> pyiceberg ──> Iceberg bronze

  Iceberg on MinIO (Nessie catalog)
     bronze ──dbt-trino──> silver ──dbt-trino──> gold
                                                  ├─> Trino ──> Superset  (BI marts)
                                                  └─> federation to live sources

  ClickHouse ──> Grafana (realtime ops dashboard)
  mutator service ──UPDATE/DELETE──> Postgres + SQL Server  (makes CDC real)
```

### Key Data Questions Explored

| # | Question | Answer | Impact |
|---|----------|--------|--------|
| 1 | Expected data volume? | ~200k rows (demo) → ~15M (standard); `loadtest` excluded | Rules Spark out; DuckDB and Trino both comfortable |
| 2 | Freshness SLA? | Seconds for the ops dashboard; minutes acceptable for BI marts | Forces a second serving engine — Iceberg small-file latency cannot meet the seconds target |
| 3 | Who consumes the output? | BI dashboards, ad-hoc federated SQL, realtime ops view | Trino + ClickHouse, split by access pattern |
| 4 | Do sources ever UPDATE or DELETE? | **No — insert-only** (`if_exists="append"`); state machines resolve to a terminal state at generation time | Mutator service required, or CDC is meaningless |
| 5 | Do Postgres and SQL Server overlap? | Zero shared tables, by design | Cross-engine conformance is a real Silver responsibility |
| 6 | How do OTel signals reach Kafka? | Add a `kafka` exporter to the collector pipelines | ~10-line config change; far cleaner than scraping Loki |

### Critical Finding: Insert-Only Sources

`PostgresSink.write()` and `SQLServerSink.write()` both use `if_exists="append" if append else "replace"` — so `stream` issues **pure `INSERT`s**. Additionally, `StateMachine.run()` (`rcd_data/utils/state_machines.py:10`) returns the **terminal** state, meaning an order is written already `delivered` or `cancelled`; intermediate transitions are computed then discarded. Master data is never rewritten during streaming.

Consequence: without intervention, Debezium would emit only `c` (create) events, forever. The following would be built but never exercised:

| Capability | Exercisable insert-only? |
|---|---|
| Debezium connector, snapshot → streaming handoff | Yes |
| `u`/`d` events, tombstones, before/after images | **No** |
| Iceberg `MERGE`/upsert, deletion vectors | **No** — dead code |
| SCD Type 2 in Silver | **No** |
| Out-of-order updates, last-write-wins, watermarks | **No** |

**Resolution:** `services/mutator` reuses the six existing lifecycle state machines (via `libs/osslab/mutate/lifecycles.py`) to walk live rows through realistic transitions with `UPDATE`, plus occasional `DELETE` (GDPR-erasure framing) to exercise tombstones. `rcd-corp` remains unmodified.

### Setup Prerequisites (verified against source)

Because oss-lab owns the source containers, each prerequisite is satisfied by oss-lab's own configuration rather than by patching rcd-corp.

| Source | Blocker | Where it is fixed |
|---|---|---|
| Postgres 16 | `wal_level=replica` by default | `compose.yaml` command flags + `platform/0-sources/postgres/init/` |
| SQL Server 2025 | `MSSQL_PID=Developer` supports CDC, but Agent is off | `MSSQL_AGENT_ENABLED=true` + `platform/0-sources/sqlserver/init/` |
| MongoDB 7 | Single node, no `--replSet` → no change streams | `platform/0-sources/mongodb/init/01_replset_init.js` |
| OTel | Collector exports only to Loki/Tempo/Prometheus | `platform/0-sources/otel-collector/config.yaml` adds a `kafka` exporter |
| All | `rcd-data generate` does `DROP` + recreate | `docs/RUNBOOK.md`: never re-run `generate` while connectors capture; `generator/entrypoint.sh` runs it once then switches to `stream` |

---

## Selected Approach

| Attribute | Value |
|-----------|-------|
| **Chosen** | Approach A, modified — DuckDB as processing engine, no Spark, no DuckLake; hybrid A+C repository layout |
| **User Confirmation** | 2026-11-29 (architecture shape → DuckDB substitution → DuckLake removal → MVP boundary); 2026-11-30 (hybrid A+C layout) |
| **Reasoning** | Approach A's one-tool-one-job shape serves all four stated purposes. DuckDB is a strictly better fit than an optional Spark profile at this scale and is the only engine able to read XLSX. DuckLake was rejected after KB evidence showed it would break three locked requirements. The hybrid layout uses the layer axis for platform config and the source axis for data flows, so both questions a reader asks have a directory answer |

---

## Key Decisions Made

| # | Decision | Rationale | Alternative Rejected |
|---|----------|-----------|----------------------|
| 1 | Two serving engines split by access pattern | Iceberg small-file latency cannot meet a seconds-level SLA, and Trino has no incremental aggregate maintenance. Claiming "realtime" on Trino-over-Iceberg would be dishonest | Single Trino serving layer |
| 2 | Profile-gated `compose.yaml` layers | Resolves "runs on a reviewer's laptop" vs "operate real clusters" — both are satisfiable if not everything runs at once | Monolithic compose file |
| 3 | Mutator service lives in `oss-lab` | Keeps `rcd-corp` a pure source; avoids cross-repo coupling and unblocks the lab immediately | Contributing `rcd-data mutate` upstream |
| 4 | Iceberg, not DuckLake, as the lakehouse format | DuckLake is single-engine (DuckDB) and restricts concurrent writes; Flink, Trino and ClickHouse all require Iceberg | DuckLake-first architecture |
| 5 | DuckDB replaces Spark entirely | KB: DuckDB "replaces Spark for many sub-terabyte analytical workloads"; also the only XLSX-capable engine present | Spark in core; Spark as opt-in profile |
| 6 | Nessie over Polaris | REST-compatible *and* adds branching, unlocking write-audit-publish as both a production pattern and the lab's best demo | Apache Polaris |
| 7 | Apicurio over Confluent Schema Registry | Confluent SR is under the Confluent Community License, not an OSS licence — it would silently violate the OSS-only constraint | Confluent Schema Registry |
| 8 | Grafana and Superset both retained | Different jobs: Grafana for pipeline ops + realtime ClickHouse; Superset for BI exploration over Trino | Consolidating onto one tool |
| 9 | DuckDB reads, pyiceberg commits | KB flags DuckDB's Iceberg write support as "still maturing" and concurrent writes as restricted | DuckDB writing Iceberg directly |
| 10 | MVP is a vertical slice, not a horizontal layer | Proves the full spine with fewest parts; later pipelines repeat a proven pattern instead of adding new risk | All-batch-first; all-seven-at-once |
| 11 | Hybrid A+C layout: `platform/` by layer, `pipelines/` by source | The two axes answer different questions and do not collide. Ordering `platform/` by layer makes compose profiles and the teaching sequence visible in the tree; by-tool ordering told the reader nothing | Single-axis layouts B, D, E, F |
| 12 | Thin `dag.py` + fat `libs/osslab` package | Solves Airflow DAG discovery, `files_*` duplication and import resolution at once. `pipelines/` holds 5 three-line `.py` files (3 batch + 2 platform); difference between pipelines lives in `pipeline.yml`, not code | `ingest.py` per pipeline; a dag-factory with no per-pipeline file |
| 13 | **oss-lab owns the source containers** | CDC prerequisites (`wal_level`, SQL Agent, replica set) cannot be met without controlling how the containers start. rcd-corp is consumed as a pip-installable generator, so the "unmodified" constraint holds properly | Patching rcd-corp's compose; `ALTER SYSTEM` + restart against its volumes |
| 14 | Airflow 3.x assets wire ingestion → transformation | Silver rebuilds when Bronze actually changes rather than on a guessed cron, and no DAG needs to reference another | Cron-scheduled dbt; `TriggerDagRunOperator` |
| 15 | **Streaming pipelines have no DAG at all** — control plane separated from data plane | Realtime data never passes through Airflow. Of the five tasks originally assigned to a "supervisor DAG", four belong elsewhere: connector registration and Flink submission to init containers, liveness and freshness to Prometheus. Only Iceberg maintenance is genuinely scheduled, and it is lakehouse-wide. The missing `dag.py` is itself the teaching signal, enforced by a contract test | A per-pipeline supervisor DAG polling connector and job health hourly — a worse version of what Prometheus already does, which would also fight Flink's own checkpoint recovery |
| 16 | Option D preserved as `docs/TEACHING.md` | Gets the course narrative without the reuse penalty of numbered directories | Numbered stage directories |

---

## Features Removed (YAGNI)

| Feature Suggested | Reason Removed | Can Add Later? |
|-------------------|----------------|----------------|
| Reverse ETL / API serving from Gold | Explicitly deselected in discovery Q2; no consumer needs it | Yes |
| DuckLake as lakehouse format | Breaks Flink writes, Trino federation and ClickHouse reads; single-node concurrency model is wrong for multi-writer | No — architecturally incompatible |
| DuckLake as CI target / comparison profile | A second format to explain for no requirement it uniquely serves | Yes |
| Apache Spark (core and opt-in profile) | DuckDB covers sub-terabyte processing; three overlapping engines would hurt the teaching goal | Yes |
| `loadtest` profile (200M+ rows) | Would dominate the lab and consume ~200 GB disk; the three extra tables do not justify it | Yes |
| Data catalog / lineage (OpenMetadata, DataHub) | Heavy, and no stated consumer; OpenLineage via Airflow is a cheaper later option | Yes |
| Great Expectations / Soda Core | dbt tests cover MVP quality needs; deferred to M5 | Yes |
| RisingWave / Materialize as realtime serving | Overlaps Flink's responsibility, muddying "why Flink?" for teaching | Yes |
| Confluent Schema Registry | Not open source — violates the stated OSS-only constraint | No — replaced by Apicurio |
| Metabase | Superset covers both Trino and ClickHouse better | Yes |
| Medallion-layer-first directory structure (B) | Fights dbt — would require dbt Mesh or awkward project nesting for no gain | Yes, if dbt Mesh is ever wanted |
| Numbered-stage directory structure (D) | Reuse penalty: a pipeline would span two numbered dirs, and configs collapse into `shared/` | Preserved as `docs/TEACHING.md` instead |
| Monorepo `apps/`+`libs/` structure (E) | Hides the seven pipelines behind config entries — better engineering, worse pedagogy | Partially adopted via the osslab package |
| Data-mesh `domains/` structure (F) | Sources do not align to business domains (Postgres spans sales, marketing and support), so ingestion would not fit | Yes, as a Gold-layer organizing principle |
| `ingest.py` per file pipeline | Three near-identical implementations; logic belongs in `osslab.ingest` parameterized by `pipeline.yml` | No |
| astronomer-cosmos for dbt-in-Airflow | Heavy dependency to take on before the spine works; layer-scoped `dbt build --select` suffices | Yes — M5 |
| Per-pipeline streaming "supervisor DAG" | Four of its five tasks belong to init containers or Prometheus; hourly health polling is strictly worse than continuous alerting and fights Flink's own recovery. Would also have taught that streaming needs orchestration | No — replaced by init containers + Prometheus rules |
| `osslab/dags/cdc.py` and `osslab/connect`/`flink` Airflow usage | Nothing in Airflow registers connectors or submits jobs any more; the REST clients move to `register.sh`/`submit.sh` | Partially — clients still useful for tests |

---

## Incremental Validations

| Section | Presented | User Feedback | Adjusted? |
|---------|-----------|---------------|-----------|
| Source landscape + insert-only finding | ✅ | Accepted; chose mutator service in `oss-lab` | Yes — mutator added to scope |
| Architecture shape (2 serving engines, Nessie, Apicurio, Spark optional) | ✅ | "Approach A but let's use DuckDB and DuckLake instead of Spark" | **Yes — Spark removed, DuckDB promoted to core engine** |
| DuckLake compatibility analysis | ✅ | "Drop DuckLake entirely" | **Yes — DuckLake removed from scope** |
| Full architecture + 7-pipeline inventory + MVP boundary | ✅ | Confirmed vertical-slice MVP | No change |
| Initial repo layout (`pipelines/` + `docker/`) | ✅ | Asked for alternative structures | Yes — six axes evaluated |
| Six layout options + scoring matrix | ✅ | "I liked the hybrid A + C" | Yes — `platform/` reordered by layer |
| DAG + code organization (thin DAG, fat package) | ✅ | Asked for the complete file tree | Yes — `platform/0-sources/` added, top-level `sources/` dropped |
| Complete ~210-file tree | ✅ | *"The real time will be via DAGs? Why?"* | **Yes — supervisor DAG removed entirely.** Streaming became declarative + init containers + Prometheus; Airflow reduced to file ingestion, dbt and Iceberg maintenance |

**Minimum Validations:** 2 — **7 completed**

---

## Suggested Requirements for /define

### Problem Statement (Draft)

Build a fully open-source data lab that ingests RCD Corp's seven heterogeneous source systems through one pipeline each — realtime CDC for the three databases and the OTel signal stream, batch for the three file feeds — into a medallion-architecture Iceberg lakehouse, serving BI marts, federated ad-hoc SQL, and a seconds-fresh operational dashboard.

### Target Users (Draft)

| User | Pain Point |
|------|------------|
| Lorenzo (portfolio) | No single public artefact demonstrates end-to-end OSS lakehouse + streaming competence |
| Lorenzo (practitioner) | No reusable reference architecture to lift into client/employer work |
| Lorenzo (learner) | Flink checkpointing, Iceberg compaction and CDC update semantics need hands-on operation, not reading |
| Students / team (teaching) | Medallion architecture is usually taught abstractly; no runnable stack shows each layer in isolation |
| Reviewer / recruiter | Cannot evaluate a data architecture that takes hours to stand up |

### Success Criteria (Draft)

- [ ] `make <layer>` starts any single layer with one command, documented per layer
- [ ] All seven pipelines land data in Iceberg Bronze, one pipeline directory per source system
- [ ] Debezium emits `u` and `d` events (not just `c`), driven by the mutator service
- [ ] Silver implements SCD Type 2 over CDC updates, verified by `assert_scd2_no_overlap`
- [ ] A Gold mart joins Postgres-sourced and SQL Server-sourced entities that share no upstream table
- [ ] A single Trino query federates Iceberg Gold with at least one live source database
- [ ] Realtime dashboard shows ClickHouse data under 10 seconds behind source
- [ ] Superset serves at least one BI dashboard from Gold marts
- [ ] The realtime path runs end to end with Airflow stopped, proving data plane and control plane are separate
- [ ] No `dag.py` exists under any `cdc_*` or `otel_*` pipeline directory, asserted by a contract test
- [ ] `pipelines/` contains no business logic — only 3-line `dag.py` files for batch and platform concerns
- [ ] Streaming liveness, consumer lag and freshness alert from Prometheus rules, not from a scheduled DAG
- [ ] Contract tests fail loudly when `pipelines/*/schema.yml` drifts from `rcd-corp/docs/sources/`
- [ ] The full stack runs within the 15 GB RAM budget at the `standard` profile
- [ ] Every component is OSI-approved open source (no Confluent Community License, no BSL)

### Constraints Identified

- Open-source licences only — explicitly excludes Confluent Community License and BSL-licensed tools
- Host budget: 16 threads, ~15 GB usable RAM, 247 GB disk
- Fixed tool choices: Kafka, Flink (realtime); Airflow, dbt (batch/transform)
- The `rcd-corp` **repository** must remain unmodified; it is consumed as a pip-installable generator, and oss-lab owns the source infrastructure
- Sources are insert-only; mutation must be introduced by the lab itself
- `rcd-data generate` performs `DROP` + recreate, which conflicts with active CDC capture
- Must satisfy four purposes simultaneously: portfolio, reference architecture, learning, teaching

### Out of Scope (Confirmed)

- Reverse ETL and API serving from Gold
- Apache Spark in any form
- DuckLake in any form
- The `loadtest` profile and its three chunked tables
- Data catalog / lineage tooling (OpenMetadata, DataHub)
- Great Expectations and Soda Core (deferred to M5)
- Cloud deployment — the lab is local-only
- Modifications to the `rcd-corp` repository

### Open Questions for /design

1. `connector.json` literal per pipeline vs templated from `pipeline.yml` — the table list is duplicated. Leaning literal for legibility, with the contract test catching drift.
2. `silver/stg/` model count — one model per bronze table is ~50 files at full scope. A codegen macro would collapse boilerplate at the cost of readability. Decide before M2 multiplies it.
3. Whether `gold/cross_system/mart_order_to_cash.sql` is the flagship demo — it is the model that proves the Postgres/SQL Server split was worth simulating, and may deserve more than one file.
4. Five KB gaps (Trino, ClickHouse, MinIO, Nessie, Apicurio) — run `/create-kb` before or during Phase 3?
5. **How Bronze asset updates reach Airflow.** Flink cannot emit Airflow assets natively, so `warehouse_dag.py`'s asset trigger needs a bridge: a watcher DAG polling Iceberg snapshot metadata, an Airflow 3 asset watcher, or Flink calling the Airflow REST API. Affects how tightly Silver tracks streaming Bronze.
6. Whether the batch `files_*` pipelines should also drop their DAGs in favour of a single generated DAG per spec. Keeping one `dag.py` each is explicit; generating them from `pipeline.yml` is DRYer. Current choice is explicit.

### Proposed Milestones

| Milestone | Contents |
|---|---|
| **M1 (MVP)** | `files_parquet` batch + `cdc_postgres` realtime + mutator → Bronze/Silver/Gold → Trino → Superset |
| M2 | `cdc_sqlserver`, `cdc_mongodb` |
| M3 | `otel_signals` → ClickHouse + Grafana realtime dashboard |
| M4 | `files_csv`, `files_xlsx` |
| M5 | Nessie write-audit-publish branching + data quality gates + Cosmos |

---

## Session Summary

| Metric | Value |
|--------|-------|
| Questions Asked | 11 |
| Approaches Explored | 3 architectural (plus 4 DuckLake-role variants, 6 layout axes) |
| Features Removed (YAGNI) | 18 |
| Validations Completed | 8 |
| KB Domains Identified | 13 (+5 gaps found) |
| Pipelines Scoped | 7 (2 in MVP) |
| Planned Files | ~210 (~90 in M1) |
| Critical Findings | 3 (insert-only sources; DuckLake incompatibility; supervisor-DAG error) |
| Design Corrections From User Challenges | 2 (DuckDB replacing Spark; streaming not orchestrated) |

---

## Next Step

**Ready for:** `/define .claude/sdd/features/BRAINSTORM_OSS_LAKEHOUSE_LAB.md`
