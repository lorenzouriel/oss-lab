# OSS Lakehouse Lab — Platform Design & Build Plan

## Context

`~/Workspace/Projects/labs/oss-lab` is empty (one commit, `.claude` plugin tree deleted in the working
tree). It will become an end-to-end open-source lakehouse that consumes the simulated source landscape
already produced by `~/Workspace/Projects/labs/rcd-corp`.

`rcd-corp` is a synthetic data generator for a fictional company (RCD Corp, São Paulo, 4 currencies) that
deliberately scatters 55 tables across six *simulated source systems* so a lakehouse has to do real
cross-store integration work. Its `foundation/lakehouse-architecture.md` already designed the medallion
layers but explicitly deferred the compute/catalog/orchestration choices. This plan closes those
decisions and builds the platform.

**Outcome:** data flows from 3 databases + 3 file formats → Iceberg bronze on SeaweedFS → silver → gold
marts, queried through Trino, charted in Superset, catalogued and lineage-tracked in OpenMetadata,
orchestrated by Airflow, with a LangGraph analyst agent traced by Langfuse.

### Decisions taken (confirmed with user)

| Decision | Choice |
|---|---|
| Transform engine | **dbt-trino for silver + gold.** Trino is the only engine that writes silver/gold. |
| File ingestion | **pandas → pyarrow → PyIceberg `append()`** — CSV/XLSX/Parquet → Iceberg bronze. A library in one Airflow task, not a second engine. |
| Scale target | **`demo` profile** (~200k rows total; largest table `attendance` ≈ 51k). |
| Source scope | Postgres (16), SQL Server (9), MongoDB (13), CSV (3), XLSX (2), Parquet (6) = **49 tables**. |
| Out of scope | OTel zone (Loki/Tempo/Prometheus) and JSON/JSONL export. |
| AI agent | **Analyst (text-to-SQL) first**, pipeline copilot second. |

### Honest caveat on scale

At the `demo` profile the entire dataset fits in memory on one machine. This platform is therefore
*deliberately over-provisioned* for the data — the value is exercising the architecture, the
governance/lineage layer and the agent, not throughput. Partitioning and compaction are included because
they are the patterns worth learning, not because 200k rows need them.

---

## Architecture

```
rcd-corp sources                    ingest                     lake: SeaweedFS (S3) + Iceberg
────────────────                    ──────                     ─────────────────────────────
Postgres   (16 OLTP)  ──┐
SQL Server  (9 ERP)   ──┼── Trino connectors ──▶ dbt-trino ──▶ bronze ──▶ silver ──▶ gold
MongoDB    (13 docs)  ──┘                                        ▲           (dbt-trino)   │
                                                                 │                         │
CSV (3) / XLSX (2) / Parquet (6) ── pandas ──────────────────────┘                         │
                            (→ pyarrow → PyIceberg.append)                                 │
                                                                                           │
          Lakekeeper (Iceberg REST catalog) ◀── Trino + PyIceberg commit here              │
                                                                                           ▼
Airflow orchestrates everything                                   Trino ──▶ Superset + LangGraph agent
OpenMetadata ingests: sources + Trino + dbt artifacts + Superset       Langfuse traces the agent
```

### Why each component sits where it does

- **Lakekeeper is mandatory, not optional.** It is the one catalog both writers commit to: Trino via
  `iceberg.catalog.type=rest`, PyIceberg via `RestCatalog`. A catalog is *required* to commit Iceberg
  metadata at all, and it is what makes the two writers see one set of tables.
- **OpenMetadata is *not* the Iceberg catalog.** It is governance/discovery/lineage. Both are needed and
  they are not substitutes — this is the most common way this stack gets mis-designed.
- **There is exactly one query engine: Trino.** It has mature Postgres, SQL Server and MongoDB
  connectors and is the only surface dbt, Superset and the agents talk to. It cannot read XLSX, so files
  are read by a **library** — `pandas.read_csv` / `read_excel` / `read_parquet`, handed to PyIceberg as
  Arrow. DuckDB was dropped: nothing ever queried it, so a second catalog-attached engine was cost
  without benefit (ADR 0001).
- **Bronze for the 3 databases is built as dbt-trino models**, not raw SQL, so lineage is unbroken from
  source column → bronze → silver → gold → chart in one dbt graph. Only file-bronze sits outside dbt.

---

## Critical source facts that shape the design

Derived from `rcd-corp/docs/sources/*.md`, `rcd_data/routing.py`, `rcd_data/generators/base.py`,
`rcd_data/sinks/*.py`, `rcd_data/tests/test_referential_integrity.py`.

1. **Append-only everywhere; no row is ever updated.** `grep` for `UPDATE|upsert|merge into|on conflict`
   over `rcd_data/` returns zero hits. `generate` = whole-table replace (`to_sql(if_exists="replace")`,
   `collection.drop()`, file overwrite). `stream` = pure `INSERT`, no dedup. **No CDC is needed.**
2. **`stream` re-emits a rolling 60-day window with brand-new UUIDs each tick.** Dedup in silver must use
   **business keys, never `id`**. Worst offenders: `social_accounts` re-appends all 36 docs every tick;
   `attendance` re-emits the same `(employee_id, date)` grain with a fresh `id`.
3. **No PK / FK / index exists in any source database.** All integrity must be asserted by dbt tests.
4. **Keys are UUID4 strings in a column named `id`**, except: `products.sku`,
   `web_sessions.session_id`, and `fx_rates` / `social_ad_spend` / `budgets` which have **no `id` at all**.
5. **Nothing is date-partitioned under `--sink native`.** `_partition_col()`
   (`generators/base.py:332`) only partitions the three OTel-routed high-volume tables. Parquet layout is
   flat: `output/parquet/<table>/data.parquet` + one `stream_<epoch_ms>.parquet` per tick.
6. **`generate` does not clear `output/parquet/`.** Stale `stream_*.parquet` files are present right now
   and cause inflated counts + real orphan-FK failures. Clean reset is
   `rm -rf output/parquet/*/stream_*.parquet` (a `rcd-corp` operation, not ours).
7. **CSV/XLSX are clean, not messy** — no injected dirt (`docs/sources/csv.md`: "meant to be the easy
   files"). The real hazard is **XLSX type-drift**: `stream` does read-modify-rewrite, so `date` →
   `datetime64` and nullable int → `float64`, and the drift *accumulates into the file*. XLSX also
   silently truncates past 1,048,575 rows.
8. **MongoDB is flat and uniform** — no nesting, no arrays, no schema drift. Dates are **ISO-8601 strings,
   not BSON dates**. `_id` is an ObjectId; **join on `id`** (UUID string).
   `social_posts.hashtags` is a comma-joined string, not an array.
9. **Timestamps are naive and containers run `TZ=UTC`** → naive == UTC.
10. **`fx_rates`** covers every day including weekends (**no gaps to fill**), but each pair is an
    independent random walk → **not triangular-arbitrage consistent**, and `BRL→USD ≠ 1/(USD→BRL)`.
    Never invert a rate; join on exact `(date, from_currency, to_currency)`.
11. **Master data is frozen** — `master_data` is not in `FACT_DOMAINS` (`main.py:58`), so dims are written
    by `generate` only and never change. **SCD1 is the honest choice**; SCD2 would be theatre.
12. **`shopping_cart_events.product_id` actually holds a SKU** → rename to `product_sku` in silver.
13. **Known-benign anomalies — document, do not "fix" or test:** `returns.created_at` can predate its
    order; 40% of `social_posts.posted_at` disagrees with `date`; `attendance` only ever covers 500
    sampled employees; `budgets` has no date column (grain `(year, quarter)`, demo = 2025 only).
14. **Pseudo-FKs that join to nothing — exclude from the model:** `stock_movements.reference_id`,
    `ab_test_exposures.session_id`, `web_sessions.utm_campaign`, `email_events.email`,
    `social_ad_spend.ad_set_id`, `rcd_card_transactions.card_id`, `expenses.department`.

### Cross-store FKs (the actual integration work)

Dimensions live in Postgres while facts live in SQL Server, MongoDB and files — silver is where this gets
stitched. Authoritative tested set (`rcd_data/tests/test_referential_integrity.py`):

| Child (store) | FK | Parent (Postgres) |
|---|---|---|
| `stock_movements` (MSSQL) | `warehouse_id` | `warehouses.id` |
| `performance_reviews` (MSSQL) | `employee_id` | `employees.id` |
| `ticket_messages` (Mongo) | `ticket_id` | `tickets.id` |
| `call_center_calls` (Mongo) | `customer_id`, `agent_id` | `customers.id`, `employees.id` |
| `engagement_surveys` (Mongo) | `employee_id` | `employees.id` |
| `campaign_events` (Parquet) | `campaign_id` | `campaigns.id` |
| `email_events` (Parquet) | `campaign_id` | `campaigns.id` |
| `inventory_snapshots` (Parquet) | `warehouse_id` | `warehouses.id` |
| `training_records` (CSV) | `employee_id` | `employees.id` |

~19 further real cross-store FKs are documented in `docs/sources/*.md` but untested (e.g.
`production_runs.product_sku`, `reviews.product_sku`, `social_ad_spend.campaign_id`,
`web_sessions.customer_id` which is 30% null). All become dbt `relationships` tests.

---

## Phase 0 — De-risking spike `[PASSED 2026-12-11, 8/8]`

Three unknowns, in order of risk. All three are now closed — see **Outcome** below. Kept here because
the next person needs to know what was asked, not just what came back.

1. **SeaweedFS + Lakekeeper.** SeaweedFS's S3 gateway has **no STS/AssumeRole**, so credential vending is
   off the table. Create the warehouse via Lakekeeper's management API with:
   `type: s3`, `flavor: s3-compat`, `path-style-access: true`, **`sts-enabled: false`**,
   `endpoint: http://seaweedfs-s3:8333`, `region: local-01`, static `access-key` credential.
2. **Trino → Iceberg write.** `CREATE TABLE`, `INSERT`, `MERGE INTO`, `ALTER TABLE ... EXECUTE optimize`,
   read back. Expected to be solid — Trino has the most mature Iceberg writer in the stack.
3. **File → Iceberg write (the one real unknown).** pandas reads a real rcd-corp file, hands it to
   PyIceberg as Arrow, `table.append()` commits to the same REST catalog, then confirm **Trino sees the
   same table** with provenance columns and grain intact. Only append is needed.
4. **dbt-trino** `dbt run` of one trivial model into `iceberg.silver`.

### Outcome — gate PASSED 2026-12-11, 8/8

`make spike` is green and idempotent (two consecutive 8/8 runs). The mechanism is recorded in
[ADR 0001](adr/0001-file-ingestion-commit-mechanism.md). Measured stack:
**SeaweedFS 4.57, Lakekeeper v0.15.1, Trino 476, PyIceberg 0.12.0, pandas 2.3.3**.

| Run | Verdict | What moved |
|---|---|---|
| 2026-12-05 | 5/10 | Trino → Iceberg fully proven; `sts-enabled: false` accepted. All 5 failures config. |
| 2026-12-11 (a) | 7/8 | `remote-signing-enabled: false` unblocked PyIceberg's writer; Trino still could not read the result. |
| 2026-12-11 (b) | **8/8** | SeaweedFS 3.80 → 4.57. Every stored object now carries correct magic bytes. |

**Settled by measurement, with the whole stack up:** total RAM **3,337 MiB of 7,504** (44%), Trino
**1.28 GiB of its 2.5 GiB limit**. So finding 6's open question is closed — 2.5 GB for Trino is
enough, Docker's allocation needs no raising, and rcd-corp's OTel zone can stay up.

The findings below are kept because they are the traps, not the verdict:

**Confirmed working — the plan's core assumptions hold:**

1. **Trino → Iceberg is fully proven.** `CREATE SCHEMA`, `CREATE TABLE`, `INSERT`, `MERGE INTO` and
   `ALTER TABLE ... EXECUTE optimize` all passed against Lakekeeper-on-SeaweedFS. Since the approved
   design makes Trino the **only** writer of silver and gold, the main transform path carries no
   remaining unknown.
2. **`sts-enabled: false` is accepted.** Warehouse creation succeeded with
   `flavor: s3-compat`, `path-style-access: true`, `sts-enabled: false` and a static access key. The
   "SeaweedFS has no STS" constraint is real and the documented workaround is sufficient.

**Required corrections — fold into the build:**

3. **`remote-signing-enabled` must be `false` on the warehouse.** Left `true` (the default),
   Lakekeeper returns `s3.signer: S3V4RestSigner` and forces
   `py-io-impl: pyiceberg.io.fsspec.FsspecFileIO` on every client, because only fsspec implements that
   signer — which drags in `s3fs` and breaks PyIceberg's writer. It buys nothing: SeaweedFS has no STS,
   so every client already holds static keys and can sign for itself.
4. **PyIceberg must run *inside* the Docker network.** Lakekeeper advertises its
   `LAKEKEEPER__BASE_URI` (`http://lakekeeper:8181`) in its `/v1/config` response, so a host-run client
   follows that hostname and dies on name resolution. This is a **design confirmation, not just a
   nuisance**: the file-ingestion step belongs in a container on `rcd-corp_default`, which is exactly how
   it will run as an Airflow task. Run the spike there too, so it tests the real topology.
5. **Trino enforces a 7-day minimum snapshot retention.** `expire_snapshots(retention_threshold => '0d')`
   is rejected with `Retention specified (0.00d) is shorter than the minimum retention configured in the
   system (7.00d)`. For a lab, lower it in the catalog properties
   (`iceberg.expire-snapshots.min-retention`, and `iceberg.remove-orphan-files.min-retention`), or test
   with `7d`. Affects the `lake_maintenance` DAG.

**Two environment facts worth recording:**

6. **The real RAM ceiling is Docker's VM, not the host** (measured 2026-12-06). `docker info` reports
   **7.33 GiB total** on this machine, while the host has 30 GB — Docker Desktop runs a fixed-size VM,
   so every `mem_limit` competes inside that 7.33 GiB and the host's free memory is irrelevant.
   rcd-corp's 8 infrastructure containers measure **1.4 GiB** in total (SQL Server 811 MB is most of
   it; Postgres 45 MB and the whole OTel zone ~350 MB are minor), leaving **~5.9 GiB for oss-lab**.
   The plan's `core` slice as budgeted — Trino 4 GB + SeaweedFS 1 GB + Lakekeeper 0.5 GB + its
   Postgres 0.5 GB = 6 GB — therefore **does not fit alongside rcd-corp**. **Resolved 2026-12-11:**
   Trino's `mem_limit` is **2,560m**, and the whole stack measures 3,337 MiB of 7,504 in use — so no
   Docker reallocation is needed and the OTel zone can stay up. Stopping it still frees ~350 MB if a
   later profile needs the room. **Check `docker info`'s `MemTotal`, never `free -g`, when sizing
   anything here.**
7. **SeaweedFS needs `-ip.bind=0.0.0.0`** alongside `-ip=seaweedfs`. `-ip` sets both the advertised *and*
   the bound address, so without the bind flag every `localhost` healthcheck inside the container gets
   connection-refused forever. Also probe the master (`:9333/cluster/status`), not the S3 port — S3
   correctly answers `403` until a request is signed, and `wget --spider` treats `403` as failure.
8. **RAM is the binding constraint, not CPU** (16 cores). The 7.33 GiB figure is Docker's VM total,
   not host free memory — see finding 6. `core` + rcd-corp measures 3,337 MiB, leaving ~4.1 GiB, but
   OpenSearch (OpenMetadata) and ClickHouse (Langfuse) still cannot be up at the same time as Airflow.
   The compose-profile split is a hard requirement, not a convenience. Trino's image derives heap from
   `MaxRAMPercentage`, so the container `mem_limit` **is** the heap control.
9. **SeaweedFS must be ≥ 4.x.** On 3.80 an `aws-chunked` upload is stored **with its HTTP chunk
   framing intact** — the manifest Avro begins `706\r` instead of `Obj\x01` — and neither Trino nor
   PyIceberg can read it back. Symptom: Trino says `Error processing metadata for table` while
   `SELECT * FROM "<table>$snapshots"` still works, because that metadata comes inline from Lakekeeper
   and only the S3-resident Avro is corrupt. **Check the object's first four bytes before suspecting
   Iceberg.**
10. **Lakekeeper's `remote-signing-enabled` must be `false`.** Left `true` (the default), every
   load-table response carries `s3.signer: S3V4RestSigner` and forces
   `py-io-impl: pyiceberg.io.fsspec.FsspecFileIO` on the client, which needs `s3fs` and breaks the
   writer. It buys nothing: SeaweedFS has no STS, so every client already holds static keys.
11. **PyIceberg 0.12 cannot read back what it wrote here.** `tbl.scan().to_arrow()` raises
   `Negative size passed to PyBytes_FromStringAndSize` on Lakekeeper's gzip manifest list. Verify an
   append with the snapshot summary's `added-records` and read back through **Trino** — which is the
   honest check anyway, since Trino is what reads bronze.

> Note: `rcd_streamer` was running during this spike, actively appending. Stop it before any row-count
> reconciliation work, or fact 2's duplicate-UUID behaviour will be indistinguishable from a pipeline bug.

---

## Build phases

Each phase ships with its tests; see **Testing strategy** for what each tier contains.

| Phase | Deliverable | Tests shipped with it |
|---|---|---|
| 0 | Spike (blocking) | manual gate: cross-engine read/write proof |
| 1 | `compose/core`: SeaweedFS, Lakekeeper(+PG), Trino w/ 4 catalogs; `bronze`/`silver`/`gold` namespaces | `docker compose config -q`; Trino catalog connectivity smoke |
| 2 | Bronze: dbt-trino models for PG/MSSQL/Mongo + pandas loader for CSV/XLSX/Parquet (49 tables) | `test_file_loader.py` on fixtures; `dbt build --empty`; bronze row-count singular test |
| 3 | Airflow DAGs + asset dependencies | `test_dag_integrity.py`, `test_dag_structure.py`, `make smoke` |
| 4 | dbt silver — conformed dims/facts, FX normalization | **the full cross-store FK suite**, business-key uniqueness, all 7 unit tests, severity triage |
| 5 | dbt gold marts + Superset dashboards | gold↔silver reconciliation, single-currency test, model contracts |
| 6 | OpenMetadata ingestion → column-level lineage | `store_failures` → `dq` schema ingested as data quality |
| 7 | LangGraph analyst agent + Langfuse | guardrail must-fail suite, graph retry test, NL→SQL eval set |
| 8 | Pipeline-copilot agent (second graph, shared Langfuse project) | copilot dry-run tests (`dbt compile` on proposed patch) |

**CI exists from phase 1**, not bolted on at the end — tier 1 and tier 2 jobs grow as phases land.

---

## Layer detail

### Bronze

- Namespaces flat (`bronze`, `silver`, `gold`); table names source-prefixed: `pg_customers`,
  `mssql_attendance`, `mongo_ticket_messages`, `file_fx_rates`.
- Every table gets `_source_system`, `_source_format`, `_ingested_at`, `_batch_id`.
- **Append-only with batch provenance.** Each run lands a full snapshot tagged with a new `_batch_id`.
  This is what makes the `stream` duplication problem tractable: bronze keeps everything, silver decides.
- Partition by `days(_ingested_at)` — exercises the pattern even though demo volumes don't need it.
- **CSV/XLSX read all-string** (`dtype=str, keep_default_na=False`), cast in silver. This makes bronze immune to the XLSX type-drift
  in fact 7 rather than inheriting it.
- **Parquet small-file fix comes free:** pandas reads the whole glob
  `output/parquet/<table>/*.parquet` in one pass → one Iceberg append → hundreds of `stream_*.parquet`
  files land as compacted data.
- Trino's MongoDB connector infers schema by sampling into a `_schema` collection; because Mongo docs are
  flat and uniform (fact 8) this works without hand-written schemas.

### Silver

- **Load semantics are explicit per table** via dbt `meta`: `snapshot` (take latest `_batch_id`) or
  `append` (dedup on business key). Default **`snapshot`**, which exactly mirrors `generate`'s
  full-replace behaviour and is the v1 flow. `stream` operation flips specific tables to `append`.
- Business keys for dedup where `id` is unusable: `attendance (employee_id, date)`,
  `social_accounts (handle, platform)`, `fx_rates (date, from_currency, to_currency)`,
  `social_ad_spend (date, platform)`, `budgets (department, year, quarter, category)`,
  `web_sessions (session_id)`, `products (sku)`.
- Cast Mongo ISO strings → `timestamp`; treat all naive timestamps as UTC.
- **FX normalization to BRL** (HQ currency) joining `(date, from_currency, to_currency)` exactly — never
  inverted, no gap-filling needed.
- Split conformed **dims** (SCD1: customers, products, employees, suppliers, stores, warehouses) from
  **facts**. Stitch the cross-store FK graph here.
- `models/silver/` carries the full `relationships` test suite from the FK tables above, plus the
  benign-anomaly exclusions documented inline so they aren't mistaken for bugs.

### Gold

Seven marts (`ops_mart` dropped — it needs the out-of-scope OTel zone):
`sales_mart`, `customer_360`, `finance_mart`, `supply_chain_mart`, `marketing_mart`, `hr_mart`,
`crisis_impact`. Note for `crisis_impact`: the generator's crisis mechanism shows up in **`sentiment` and
ticket/call volume**, *not* in the `created_at` distribution.

### Enrich — LLM classification (Phase 9, `enrich` namespace)

A fourth medallion namespace sitting **between silver and gold**, written by Airflow's first-party
`@task.llm` (`apache-airflow-providers-common-ai`, built on pydantic-ai). dbt cannot call an LLM, so this
is an Airflow DAG; dbt then declares `enrich.*` as a **source** so lineage still flows into gold.

**Why its own namespace and not silver or gold.** Silver must stay deterministic and reproducible —
LLM output is neither. Gold is aggregation. So enrichment gets its own layer with three rules:

- **Materialized once, keyed by a content hash.** An unchanged input is never re-classified. Without
  this, every `dbt build` re-bills the model and labels drift between runs for the same row.
- **Append-only with the model id and prompt version recorded**, so a label can always be traced to what
  produced it.
- **Tests assert the envelope, not the label**: value ∈ allowed set, non-null, coverage ≥ threshold,
  cache-hit rate, cost/latency bounds. You cannot unit-test a specific LLM answer.

> **Honest constraint on this corpus.** Every free-text field in rcd-corp is templated *from* the label
> it would be classified against, or is constant: `ticket_messages.body` is
> `f"Message {i} regarding ticket {category}."`, `social_comments.body` is one of three strings chosen
> *by* `sentiment`, `reviews.body` is chosen by `rating`, and `community_forum_posts.body` is the same
> constant for all 200 rows. **Sentiment or topic classification here would be circular or degenerate.**
> Design around it rather than pretending otherwise.

Two scenarios that remain genuinely useful:

1. **Ticket misroute detection (feeds gold).** `tickets.subject` is drawn by a *separate*
   `weighted_choice` call from `tickets.category`, so the two disagree on a large fraction of rows. The
   LLM reads **only the subject** and predicts a category (`output_type=Literal[...]`); comparing that to
   the stored `category` yields a real misroute-rate metric for `customer_360` and `crisis_impact`.
   Because the subject literally contains a category word, a regex gives **ground truth** — which makes
   this the rare LLM task with a real accuracy test. Keeping the classification easy is deliberate: a
   failure then means wiring, not model quality.
2. **Failure triage (feeds the copilot).** Classify genuine free-form text — dbt/Airflow error strings —
   into `schema_drift | fk_violation | infra | benign_warn | unknown`, with `@task.llm_branch` routing to
   a remediation branch. Non-circular, and the label becomes the metadata filter for runbook retrieval.

### Orchestration (Airflow 3)

DAGs: `bronze_postgres`, `bronze_sqlserver`, `bronze_mongodb`, `bronze_files` → (assets) →
`transform_dbt` (`dbt build`) → `catalog_sync` (OpenMetadata) ; plus `lake_maintenance`
(`ALTER TABLE ... EXECUTE optimize` / `expire_snapshots` / `remove_orphan_files`),
`enrich_classify` (Phase 9) and `catalog_runbooks` (Phase 10).

### Governance (OpenMetadata)

Ingest in this order so lineage resolves: source DBs → Trino (sees all Iceberg tables) → **dbt artifacts**
(`manifest.json`, `catalog.json`, `run_results.json`, published to SeaweedFS) → Superset. Result is
column-level lineage from source column to dashboard. File-bronze is the one manual stitch.

### Agent (LangGraph + Langfuse)

Phase 7 — analyst: `classify_intent → retrieve_schema (OpenMetadata) → draft_sql → validate → execute →
interpret`. `validate` runs `EXPLAIN`, rejects non-`SELECT`, forces a `LIMIT`, and allows `iceberg.gold`
only; failures loop back to `draft_sql`. Execution uses a **read-only Trino user** with a statement
timeout and max-scanned-bytes cap. Langfuse supplies tracing, prompt versioning, cost, and an NL→SQL eval
set. Phase 8 adds the copilot graph (Airflow/dbt failure triage) sharing the same Langfuse project.

### Runbook RAG (Phase 10)

A corpus of operational runbooks for debugging this platform, embedded and retrieved by both agents.

**The corpus already exists in prose**: the Phase 0 findings above, the 14 critical source facts, and
every "Watch out" block in the backlog. Phase 10 turns them into structured, retrievable documents
rather than inventing new content — which is why it is cheap and why it is worth doing.

- **Format**: one markdown file per runbook under `docs/runbooks/`, with YAML front-matter carrying
  `id`, `title`, `component`, `severity` and **`symptoms` as exact error strings**. Body sections are
  fixed: Symptom / Root cause / Fix / Verify / Related. The exact error strings matter because retrieval
  is driven by real log text, not by prose similarity.
- **Store**: `pgvector` in the `ai` profile (~256 MB, HNSW index). The corpus is small — tens of
  documents, a few hundred chunks. *Alternative worth knowing:* embeddings as an Iceberg table with
  brute-force cosine in Trino adds **zero** containers and inherits lineage, dbt tests and OpenMetadata
  for free; at this corpus size both perform fine, so the choice is about what you want to exercise.
- **Ingestion**: a `catalog_runbooks` DAG chunks, embeds and upserts, **keyed by content hash** so
  unchanged runbooks are not re-embedded.
- **Retrieval is hybrid, not pure vector.** The Phase 9 failure classification supplies `component` and
  `category` as metadata filters alongside the vector search. Filtering first is what makes retrieval
  land on the right runbook instead of the most lexically similar one.
- **Consumers**: the copilot gains `retrieve_runbook` between `read_failure` and `diagnose`; the analyst
  agent gains it for "why does this number look wrong" questions, which is how the benign-anomaly
  decisions (OSS-057) become answerable instead of tribal knowledge.
- **Guardrails**: answers must cite runbook IDs; an empty retrieval must say so rather than improvise.
  A Langfuse eval set of failure-text → expected-runbook pairs scores retrieval, not just generation.

> The copilot must consult the benign-anomaly runbook **before** proposing any patch. The known-benign
> anomalies warn on every single run, and an agent that "fixes" them would quietly destroy the severity
> triage that makes the whole test suite trustworthy.

---

## Testing strategy

Because **no source database has a single PK, FK or index** (fact 3), dbt tests are the only integrity
guarantee anywhere in this platform. Tests are therefore a first-class deliverable per phase, not a
follow-up.

### Four tiers, by what infrastructure they need

| Tier | Needs | Runs | Content |
|---|---|---|---|
| 1 | nothing | CI, every push (seconds) | DAG integrity/structure, Python unit tests, `dbt parse`, lint |
| 2 | `compose core` (4 containers) | CI, every push (~2 min) | `dbt build --empty`, dbt unit tests |
| 3 | live rcd-corp data | Airflow in-pipeline + nightly CI | full `dbt build`, data tests, DAG smoke |
| 4 | post-load | after each run | `store_failures` → Iceberg, OpenMetadata data-quality ingest |

The tier-2 trick is **`dbt build --empty`**: it limits every `ref`/`source` to zero rows but still executes
the model SQL against real Trino/Iceberg. Every dialect error, bad column reference and broken dependency
is caught in CI with no source data and no generator run.

### Tier 1 — Airflow DAG tests (`tests/dags/`)

Use `from airflow.dag_processing.dagbag import DagBag` — this moved package in Airflow 3 (it was
`airflow.models` in 2.x).

`test_dag_integrity.py` — parametrized across every DAG:
- `assert dagbag.import_errors == {}` (catches a bad import in any DAG file)
- every DAG has `owner`, `retries`, `tags`, and a non-null `schedule`
- `dag_id`s unique and prefixed `bronze_` / `transform_` / `catalog_` / `maintenance_`
- no cycles; no orphaned tasks
- **declared-connection check**: scan DAGs for `conn_id` usage and assert each is in an allowlist, so a
  missing Airflow connection fails in CI rather than at runtime
- **asset wiring check**: assert each `bronze_*` DAG's outlet asset appears in `transform_dbt`'s schedule.
  This wiring is the most likely thing to silently break and the least likely to be noticed.

`test_dag_structure.py` — `assert_dag_dict_equal({task_id: [downstream...]}, dag)` per DAG, pinning the
dependency graph.

`tests/ingestion/test_file_loader.py` — pure pytest over the pandas loader against **small fixture files
committed to the repo** (a 3-row CSV, a tiny XLSX, two `.parquet` files). Asserts all-string typing is
applied, `_source_*`/`_batch_id` columns are stamped, `_batch_id` is unique per run, and the Parquet glob
picks up **both** `data.parquet` and `stream_*.parquet`.

> **Gotcha:** `dag.test()` needs an initialized metadata DB (`airflow db migrate`) and the DAG to live in a
> configured bundle. An in-memory DAG inside a pytest function fails with
> `Cannot create DagRun ... because the dag is not serialized`. So DAG *execution* smoke lives in
> `make smoke` inside the Airflow container (tier 3) — tier 1 only parses and inspects.

### Tier 2 — dbt unit tests (`unit_tests:` in YAML, fixtures not real data)

This is where the actual transformation logic risk lives:

| Unit test | Guards |
|---|---|
| `test_dedup_keeps_latest_batch` | two `_batch_id`s, same business key → one row from the latest |
| `test_stream_duplicate_collapse` | same `(employee_id, date)` with two different UUIDs → 1 row |
| `test_fx_never_inverts` | given only `BRL→USD`, a `USD→BRL` conversion must not silently invert (fact 10) |
| `test_mongo_iso_string_cast` | ISO-8601 string → timestamp, naive treated as UTC (facts 8, 9) |
| `test_hashtags_split` | comma-joined string → array (fact 8) |
| `test_product_id_is_sku` | `shopping_cart_events.product_id` → `product_sku` (fact 12) |
| `test_xlsx_varchar_cast` | `float64`-drifted int and `datetime64`-drifted date cast correctly (fact 7) |

### Tier 3 — dbt data tests

**Generic/schema tests.** `relationships` for all 10 tested + ~19 untested cross-store FKs; `unique` +
`not_null` on silver dim keys; `accepted_values` on status enums.

**`dbt_utils.unique_combination_of_columns` on every business key** — `attendance (employee_id, date)`,
`fx_rates (date, from_currency, to_currency)`, `social_ad_spend (date, platform)`,
`budgets (department, year, quarter, category)`, `social_accounts (handle, platform)`,
`web_sessions (session_id)`. **These are the tests that catch the `stream` duplication bug (fact 2)**, the
single most likely real failure mode in this pipeline.

**Severity discipline — the most important testing decision here.** The benign anomalies must not be
error-level, or the suite is red on day one and everyone learns to ignore it:

| Known-benign anomaly | Treatment |
|---|---|
| `web_sessions.customer_id` 30% null | no `not_null`; documented in YAML |
| `returns.created_at` predates its order | singular test, `severity: warn` |
| 40% of `social_posts.posted_at` ≠ `date` | `severity: warn` with `warn_if` threshold |
| `attendance` covers only 500 of 4,200 employees | warn-level row-count test; `relationships` still holds |
| nulls-always columns (`stores.manager_employee_id`, …) | deliberately no `not_null`, with a comment |
| pseudo-FKs (fact 14 trap list) | **no tests and not modelled**; each named in `sources.yml` |

**Singular tests** (`dbt/tests/`):
- `assert_bronze_rowcounts_match_demo_formulas.sql` — vs documented demo counts (orders 10,000 ·
  attendance 51,600 · web_sessions 25,000 · fx_rates 5,760 · budgets 180). **Must be `warn` for Parquet
  sources**, because stale `stream_*.parquet` (fact 6) inflates counts — erroring here would misdiagnose a
  known `rcd-corp` artifact as a pipeline bug. Failure message points at the cleanup command.

  > **These five counts are measured, not estimated.** A full `demo` generation at `--seed 42` was
  > run against the generator on 2026-12-06: **49 routed tables, 196,414 rows total**, and all 48 of
  > `test_referential_integrity.py`'s cross-store FK assertions green. `attendance` is exactly
  > **51,600**, not the ≈51,400 an earlier draft of this plan carried. The run used a temporary local
  > fork of the generator, since deleted (ADR 0002); the numbers are properties of rcd-corp's
  > generator at that seed and reproducible there with
  > `rcd-data generate --profile demo --seed 42 --sink parquet`.
- `assert_no_orphan_cross_store_fks.sql` — consolidated view of the FK suite
- `assert_gold_reconciles_to_silver.sql` — mart revenue == sum of silver facts
- `assert_single_currency_in_gold.sql` — everything normalized to BRL

**Model contracts** (`enforced: true`) on silver dims and gold marts, so source drift breaks the build
loudly instead of quietly changing a dashboard.

> **Source-freshness trap:** `dbt source freshness` must key on **`_ingested_at`, never a business
> timestamp**. Business dates sit in a fixed historical window (2025-01-01 + 360 days) and never advance,
> so freshness on `orders.created_at` would report permanently stale.

### Tier 4 — failures as data

`+store_failures: true` persists failing rows as Iceberg tables in a `dq` schema → queryable in Trino,
chartable in Superset, and ingestible by OpenMetadata so test results show up next to the lineage graph.

### Agent tests (phases 7–8)

- **Guardrail must-fail suite** (pytest): `DROP TABLE`, a query touching `iceberg.silver`, a missing
  `LIMIT`, and a scan-cap violation must each be refused by `validate` *before* execution.
- **Deterministic graph tests**: mock the LLM and assert the `validate → draft_sql` retry loop actually
  fires on an `EXPLAIN` failure rather than returning the bad SQL.
- **Langfuse eval set**: NL→SQL pairs scored on result-set equality, tracked across prompt versions.

### CI (`.github/workflows/ci.yml`) and Make targets

Job 1 = tier 1 (always). Job 2 = tier 2 with `compose core` as service containers. Nightly = tier 3
against a freshly generated `demo` dataset. Targets: `make test-dags`, `make test-dbt-unit`,
`make test-dbt`, `make smoke`, `make test` (1+2).

---

## Repo layout

```
oss-lab/
  docs/architecture.md
  compose/            docker-compose.{core,orchestration,bi,gov,ai}.yml  .env.example
  infra/
    seaweedfs/s3.json                 # static identities (no STS)
    lakekeeper/bootstrap.py           # warehouse via management API
    trino/etc/catalog/{iceberg,postgres,sqlserver,mongodb}.properties
    superset/superset_config.py
    openmetadata/ingestion/*.yaml
  ingestion/files/     run.py  readers.py                      # pandas -> pyarrow -> PyIceberg
  dbt/  dbt_project.yml profiles.yml packages.yml   # dbt_utils, dbt_expectations
        models/{bronze,silver,gold}/                # schema.yml carries data + unit tests
        macros/  tests/                             # tests/ = singular tests
        unit_test_fixtures/
  airflow/dags/
  agent/  graph/  tools/  evals/
  tests/
    dags/        test_dag_integrity.py  test_dag_structure.py
    ingestion/   test_file_loader.py
    fixtures/    tiny.csv  tiny.xlsx  parquet/{data,stream_1}.parquet
    agent/       test_guardrails.py  test_graph_retry.py
    conftest.py
  .github/workflows/ci.yml
  Makefile
```

### Wiring to rcd-corp

**Settled in [ADR 0002](adr/0002-source-data-provenance.md): oss-lab consumes rcd-corp, and keeps no
copy of the generator.** A self-contained alternative was briefly possible (a reduced fork of the
generator was vendored, then deleted) and is rejected: it would spend 3 more containers on a host
where RAM is already the binding constraint, a lakehouse that generates its own sources has quietly
removed the integration problem it exists to solve, and a second copy of the generator can only
drift from the one the pipeline actually reads.

Two couplings, both read-only:

1. **Network** — oss-lab services join rcd-corp's existing compose network `rcd-corp_default` as
   `external` to reach `rcd_postgres:5432`, `rcd_sqlserver:1433`, `rcd_mongodb:27017`.
   rcd-corp must be up first.
2. **Files** — bind-mount `~/Workspace/Projects/labs/rcd-corp/output` **read-only at `/sources`**
   (not `/output` — the path should say it is read, never written) into the file-ingestion
   container.

Source data is produced over there, not here:
`rcd-data generate --profile demo --seed 42 --sink native` (and `--sink parquet`).

**Read-only means the whole project, not just its files.** Never write into rcd-corp's databases,
and treat any rcd-corp change as out of scope unless asked.

**So rcd-corp owns the source contract, and this plan mirrors it.** Two of its files are the
authority to read before writing bronze or silver:

- `rcd_data/routing.py` — the 49 tables and their destinations. EPIC-02 enumerates them; this plan's
  scope table mirrors them.
- `rcd_data/tests/test_referential_integrity.py` — the **authoritative cross-store FK list** silver
  must stitch, tabulated under *Cross-store FKs* above and the input to the `relationships` suite.

Test fixtures for `tests/ingestion/test_file_loader.py` are **truncated copies of rcd-corp's real
output** (a 3-row slice of a real CSV, a tiny XLSX, two small `.parquet` files), committed to this
repo. Real files are better evidence than generated ones, and they keep tier 1 free of any
dependency on rcd-corp being present.

### Container/resource budget

~22 containers on top of rcd-corp's 10. Langfuse v3 alone needs PG + ClickHouse + Redis + S3 (point its S3
at SeaweedFS and reuse it); OpenMetadata needs PG + OpenSearch + an ingestion container. **Hence the
compose profiles** — `core` (~6) is usable alone; bring up `bi` / `gov` / `ai` only when working on them.
Never needs to be all-up at once.

---

## Verification

End-to-end acceptance, beyond the automated tiers above:

1. **Phase 0 gate (blocking):** a table PyIceberg commits is readable by Trino, with provenance
   columns and grain intact. `make spike` is that gate and exits non-zero on failure.
2. **`make test`** green — tier 1 + tier 2, no source data required.
3. **`make test-dbt`** green against live `demo` data — the cross-store FK suite is the real signal here.
   Expect the Parquet row-count test to *warn* until `rm -rf output/parquet/*/stream_*.parquet` is run in
   `rcd-corp`; confirm it goes quiet afterwards, which proves the test discriminates artifact from bug.
4. **Cross-writer agreement:** a bronze table PyIceberg wrote and a silver table dbt-trino wrote reconcile on the same aggregate.
5. **Lineage:** in OpenMetadata, trace `customers.id` in Postgres → bronze → silver → gold → a Superset
   chart, and confirm dbt test results appear alongside it.
6. **Superset:** one dashboard per gold mart rendering off `iceberg.gold`.
7. **Agent:** NL→SQL eval set scored in Langfuse, and the guardrail suite confirms a `DROP` and a
   non-gold query are both refused *before* execution.
8. **Iceberg maintenance:** `expire_snapshots` + `optimize` run and measurably reduce file count — most
   visible on the Parquet-sourced bronze tables.
9. **Idempotency:** run the full pipeline twice; silver/gold row counts must not change (this is what
   proves the latest-batch-wins semantics actually work).

## Open items (deliberately deferred)

- `stream` mode operation (changes silver to `append` semantics for specific tables).
- OTel zone → `ops_mart` (needs Loki/Tempo/Prometheus API reads or a second collector exporter).
- `standard` / `loadtest` profiles — architecture supports them, sizing does not yet.
- JSON/JSONL ingestion (would need `rcd-data generate --sink jsonl`, which writes all 55 tables
  unrouted).
- A self-contained source stack (oss-lab generating into its own databases) — **rejected** in
  [ADR 0002](adr/0002-source-data-provenance.md), not deferred; the generator fork that made it
  possible has been deleted. Revisit only if rcd-corp becomes unavailable, or if CI needs tier 3
  without it.
