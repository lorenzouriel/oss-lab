# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository state: EPIC-00 built, everything after it is still plan

| Exists | Not yet |
|---|---|
| `docs/` — `PLAN.md`, 11 epics, ADR 0001/0002 | `dbt/`, `airflow/`, `ingestion/`, `agent/`, `tests/` |
| `infra/` — `core` slice, bootstrap, Phase 0 gate | `docs/runbooks/`, `pyproject.toml`, CI |
| `Makefile`, `.gitignore` | the `orchestration`/`bi`/`gov`/`ai` compose slices |

So `make core-up`, `make bootstrap` and `make spike` run today. Every other target in "Commands"
below is a **contract to be created**.

Two things in git history, both deliberate:

- `data_gen/` — a reduced fork of rcd-corp's generator, vendored then **deleted**. oss-lab consumes
  rcd-corp and keeps no second copy ([ADR 0002](docs/adr/0002-source-data-provenance.md)). At
  `fb25586` if ever needed; don't reintroduce without revisiting that ADR.
- The first commit's `.claude/` plugin tree — 1095 files deleted in the working tree but **not
  staged**. `OSS-017` resolves that deliberately so `git status` becomes readable.

### Read this before touching anything

**This working tree has lost files four times.** Twice the whole scaffold and `.venv`; once everything
but `docs/`/`CLAUDE.md`/`.git` *including tracked files*; once `docs/adr/`. The recorded
`git clean -fdx` diagnosis cannot be the whole story — git clean does not remove tracked files. The
only reliable pattern is **files created in the current session**.

- **Commit early and often.** The backlog's Definition of Done: uncommitted work is not done work.
- Never run `git clean -fdx` (or suggest it) — it takes `.env`, `.venv` and anything not yet added.
- After any surprising absence, `git status` before `git restore`, and re-read a file before editing
  it rather than trusting what you wrote earlier in the session. `infra/requirements.txt` was silently
  reverted mid-session and the stale copy got committed.

## Where the authority lives

| File | Role |
|---|---|
| `docs/PLAN.md` | Architecture, the 14 numbered **critical source facts**, testing strategy, repo layout. The design authority. |
| `docs/tasks/README.md` | Epic index, dependency order, conventions, Definition of Done, test tiers. |
| `docs/tasks/EPIC-NN-*.md` | Stories `OSS-NNN` with acceptance criteria and **"Watch out"** blocks citing the numbered facts. |

Epics map 1:1 onto the plan's phases (`EPIC-04` *is* Phase 4, through `EPIC-10` / Phase 10). Before
starting a story, read its "Watch out" block — those are traps that have already cost time.

## Architecture

An open-source lakehouse over the synthetic source landscape produced by the sibling project
`~/Workspace/Projects/labs/rcd-corp`. 49 tables across 6 stores → Iceberg medallion → LLM enrichment →
marts → BI + agents, with a runbook RAG the agents retrieve from.

```
Postgres (16) ─┐
SQL Server (9) ─┼─ Trino connectors ─┐
MongoDB (13)  ─┘                     ├─▶ bronze ─▶ silver ─┬────────────▶ gold   (dbt-trino)
CSV(3)/XLSX(2)/Parquet(6) ─ pandas ──┘  on SeaweedFS (S3)  └─▶ enrich ───┘
                                        + Iceberg              (Airflow @task.llm — NOT dbt)
            Lakekeeper (Iceberg REST catalog) ── Trino + PyIceberg commit here

Airflow 3 orchestrates · OpenMetadata ingests lineage · Trino ▶ Superset
docs/runbooks/ ▶ pgvector ▶ hybrid RAG ─┐
                                        ├─▶ LangGraph analyst + copilot agents (Langfuse-traced)
                      enrich.failure_classification ─┘
```

### The six design decisions that explain everything else

1. **There is exactly one query engine: Trino.** It has mature Postgres, SQL Server and MongoDB
   connectors, and it is the only surface dbt, Superset and the agents talk to. It cannot read XLSX, so
   files are read by a **library**, not a second engine: `pandas` → `pyarrow` → PyIceberg `append()`,
   inside one Airflow task. DuckDB was considered and dropped — nothing ever queried it, so its Iceberg
   extension, S3 secret and `oauth2` workaround bought nothing ([ADR 0001](docs/adr/0001-file-ingestion-commit-mechanism.md)).
2. **Lakekeeper is mandatory.** It is the one catalog both writers commit to: Trino via
   `iceberg.catalog.type=rest`, PyIceberg via `RestCatalog`. Without it they could not see one set of
   tables, and PyIceberg could not commit metadata at all.
3. **OpenMetadata is not the Iceberg catalog.** Lakekeeper is the runtime catalog engines commit to;
   OpenMetadata is governance/discovery/lineage. Both are needed. Conflating them is the most common way
   this stack gets mis-designed.
4. **dbt-trino is the only writer of silver and gold**, and bronze for the three databases is built as
   dbt models rather than raw SQL — so lineage is unbroken from source column to chart in one dbt graph.
   File-bronze (pandas/PyIceberg) is the single deliberate gap, stitched manually in `OSS-095`.
5. **Bronze is append-only with batch provenance.** Every run lands a full snapshot stamped
   `_source_system` / `_source_format` / `_ingested_at` / `_batch_id`, partitioned by
   `days(_ingested_at)`. Bronze keeps everything; silver decides what is authoritative. One shared macro
   stamps all 49 tables — not 49 copies (`OSS-027`).
6. **LLM output lives in its own `enrich` namespace, never in silver or gold.** Silver must stay
   deterministic and reproducible; LLM output is neither, and gold is aggregation. dbt cannot call an
   LLM, so `enrich` is written by an Airflow `@task.llm` DAG and declared back to dbt as a **source** so
   lineage still reaches gold. Enrichment is **materialized once, keyed by a content hash**
   (`OSS-121`) — without that, every `dbt build` re-bills the model *and* labels drift between runs for
   the same row, which silently makes gold non-reproducible.

Namespaces are flat (`bronze`, `silver`, `enrich`, `gold`, `dq`); table names carry a source prefix
(`pg_customers`, `mssql_attendance`, `mongo_ticket_messages`, `file_fx_rates`).

### Scale is deliberately over-provisioned

The `demo` profile is ~200k rows total and fits in memory on one machine. Partitioning, compaction and
`MERGE INTO` are in scope because they are the patterns worth exercising, **not** because the data needs
them. Don't tune them; don't argue them away either.

## Coupling to rcd-corp (read-only, both directions)

Settled in [`docs/adr/0002-source-data-provenance.md`](docs/adr/0002-source-data-provenance.md):
**oss-lab consumes rcd-corp and keeps no copy of the generator.** A self-contained alternative was
rejected — +3 containers on a RAM-bound host, a lakehouse that generates its own sources has removed
the integration problem it exists to solve, and a second copy of the generator can only drift from
the one the pipeline actually reads.

1. **Network** — all oss-lab services join rcd-corp's compose network `rcd-corp_default` as `external`,
   reaching `rcd_postgres:5432`, `rcd_sqlserver:1433`, `rcd_mongodb:27017`. rcd-corp must be up first.
2. **Files** — bind-mount `~/Workspace/Projects/labs/rcd-corp/output` **read-only at `/sources`**
   (`csv/`, `xlsx/`, `parquet/<table>/` beneath it) into the file-ingestion container. Mount it at
   `/sources`, never `/output`: the path should say it is read and never written. The read-only mount
   is deliberate — this pipeline must never mutate the source project.

Data is produced over there, not here: `rcd-data generate --profile demo --seed 42 --sink native`
(and `--sink parquet`). Treat any `rcd-corp` change as out of scope unless asked.

**Read-only means the whole project, not just its files** — never write into rcd-corp's databases.

**rcd-corp owns the source contract; this plan mirrors it.** Two of its files are the authority:
`rcd_data/routing.py` (the 49 tables and their destinations) and
`rcd_data/tests/test_referential_integrity.py` (the **cross-store FK list** silver must stitch —
48 assertions, tabulated in `PLAN.md § Cross-store FKs`). Fixtures for
`tests/ingestion/test_file_loader.py` are **truncated copies of rcd-corp's real output**, committed
here, so tier 1 needs nothing — not even rcd-corp present.

**Anything touching the lake must run in a container on `rcd-corp_default`, never from the host** —
Lakekeeper advertises its in-network `LAKEKEEPER__BASE_URI` in `/v1/config`, so a host-run client
follows `http://lakekeeper:8181` and dies on name resolution.

## Commands (the contract from `OSS-010`; none exist yet)

Create these as `make help`-documented targets:

```bash
make venv                       # local Python env
make core-up / core-down        # compose `core` slice (SeaweedFS, Lakekeeper+PG, Trino)
make core-reset / core-logs / ps
make bootstrap                  # idempotent: S3 bucket + Lakekeeper bootstrap + warehouse
make spike                      # Phase 0 cross-engine write proof; exits non-zero on failure
make test                       # tier 1 + tier 2 — the gate for every story
make test-dags                  # tier 1
make test-dbt-unit              # tier 2
make test-dbt                   # tier 3, needs live demo data
make smoke                      # tier 3, real DAG execution inside the Airflow container
```

`core-up` must wait on Trino's `"starting":false` flag, not merely `/v1/info` — Trino answers that
endpoint well before it can serve queries. Put the wait in `infra/scripts/wait_for_trino.sh`, not inline.

### Compose profiles exist because of RAM

Five files: `infra/compose.{core,orchestration,bi,gov,ai}.yml`. ~23 containers on top of
rcd-corp's 8.

**The budget is Docker's VM, not the host.** `docker info` reports **7.33 GiB total** (7,504 MiB)
here while the host has 30 GB — Docker Desktop runs a fixed-size VM, so `free -g` tells you nothing
useful. Measured 2026-12-11 with `core` + rcd-corp both up:

| | Limit | In use |
|---|---|---|
| Trino | 2,560m | 1.28 GiB |
| SeaweedFS | 768m | 204 MiB |
| Lakekeeper + its PG | 512m + 256m | 183 MiB |
| rcd-corp (8 containers) | — | 1.61 GiB (SQL Server 1.09 GiB) |
| **total** | | **3,337 MiB — 44%** |

The plan's original budget (Trino 4 GB + SeaweedFS 1 GB + Lakekeeper 0.5 + PG 0.5 = 6 GB) would not
have fitted. **Trino at 2,560m is the settled answer** — it uses half its limit, so Docker needs no
reallocation and rcd-corp's OTel zone can stay up. Stopping that zone still frees ~350 MB if a later
profile needs it; oss-lab ingests none of it.

**`gov` (OpenSearch) and `ai` (ClickHouse + pgvector) cannot both be up, and neither comfortably
alongside Airflow.** Cycling
profiles is the intended workflow, not a workaround. Every service needs an explicit `mem_limit`; for
Trino the `mem_limit` *is* the heap control (the image derives heap from `MaxRAMPercentage`) — don't
hand-write `jvm.config`.

The `ai` profile carries Langfuse (PG + ClickHouse + Redis, **S3 pointed at SeaweedFS** rather than a
second MinIO) plus the RAG store (`pgvector`, ~256 MB, HNSW index).

## Testing: four tiers, and why they are a per-phase deliverable

**No source database has a single PK, FK or index** (`pandas.to_sql` emits none), so dbt tests are the
only integrity guarantee anywhere in this platform. Tests ship with each phase; there is no testing epic
to defer into.

| Tier | Needs | Runs | Content |
|---|---|---|---|
| 1 | nothing | CI every push (seconds) | DAG integrity/structure, file-loader unit tests, agent guardrails, `dbt parse`, ruff |
| 2 | `compose core` | CI every push (~2 min) | `dbt build --empty`, dbt unit tests |
| 3 | live `demo` data | Airflow in-pipeline + nightly | full `dbt build`, data tests, `make smoke` |
| 4 | post-load | after each run | `store_failures` → `dq` schema → OpenMetadata data quality |

**`dbt build --empty` is the workhorse.** It limits every `ref`/`source` to zero rows but still executes
model SQL against real Trino/Iceberg — catching dialect errors, bad columns and broken `ref`s in CI with
no source data at all. It is also the dry-run gate for the copilot agent's patches (`OSS-113`).

**Severity discipline is the single most important testing decision here** (`OSS-057`). The generator's
known-benign anomalies must be `warn`, never `error`, or the suite is red on day one and everyone learns
to ignore it. A reviewer must be able to tell "known-benign" from "nobody has looked at this yet"
without reading rcd-corp's source — so every such decision carries a one-line "why this is expected"
note in YAML. The warn/error distinction must survive into OpenMetadata (`OSS-096`) **and into the
phase-9 failure classifier**, whose `benign_warn` class is what stops the copilot patching expected
behaviour.

**LLM output is tested by its envelope, not its answer** (`OSS-125`). You cannot assert a specific
model response, so assert: value ∈ the declared `Literal` set, no nulls, coverage ≥ threshold,
**zero LLM calls on a no-op re-run** (proves the hash cache works), and bounded cost/latency. Tier-1
tests mock the model — no network calls in CI. The one exception is `OSS-124`, where a regex over
`tickets.subject` supplies real ground truth and a genuine accuracy assertion is possible.

## Source-data traps that change the code you write

Full list: `docs/PLAN.md § Critical source facts` (facts 1–14). The ones that bite hardest:

- **Dedup on business keys, never `id`.** `stream` re-emits a rolling 60-day window with brand-new
  UUID4s each tick, so a `unique` test on `id` would never notice duplication. Business keys:
  `attendance (employee_id, date)`, `social_accounts (handle, platform)`,
  `fx_rates (date, from_currency, to_currency)`, `social_ad_spend (date, platform)`,
  `budgets (department, year, quarter, category)`, `web_sessions (session_id)`, `products (sku)`.
- **Never invert an FX rate.** Each pair is an independent random walk, so `BRL→USD ≠ 1/(USD→BRL)` and
  rates are not triangular-arbitrage consistent. Join on exact `(date, from_currency, to_currency)`.
  Every day including weekends is covered, so **no gap-filling** — don't write logic that never fires.
- **Append-only everywhere; no row is ever updated. No CDC is needed.** `generate` is whole-table
  replace, `stream` is pure `INSERT`.
- **Read CSV/XLSX all-string** (`dtype=str, keep_default_na=False`), cast in silver. XLSX `stream` does read-modify-rewrite, so
  `date` → `datetime64` and nullable int → `float64`, and the drift accumulates into the stored file.
  Varchar bronze is immune to it. (CSV/XLSX are otherwise clean — no injected dirt to handle.)
- **`shopping_cart_events.product_id` holds a SKU.** Leave it in bronze; rename to `product_sku` in silver.
- **Mongo: join on `id` (UUID string), never `_id` (ObjectId).** Dates are ISO-8601 strings, not BSON
  dates — bronze keeps them as strings, silver casts. `social_posts.hashtags` is a comma-joined string,
  not an array. Docs are flat, uniform and scalar-only, so Trino's sampled schema inference is reliable.
- **SCD1, not SCD2.** `master_data` is not in `FACT_DOMAINS`, so dims are written by `generate` only and
  never change. SCD2 would be theatre.
- **Seven pseudo-FK trap columns join to nothing** and must be documented but never modelled or
  `relationships`-tested: `stock_movements.reference_id`, `ab_test_exposures.session_id`,
  `web_sessions.utm_campaign`, `email_events.email`, `social_ad_spend.ad_set_id`,
  `rcd_card_transactions.card_id`, `expenses.department`.
- **Every free-text field is templated from the label it would be classified against, or is constant.**
  `ticket_messages.body` is `f"Message {i} regarding ticket {category}."`; `social_comments.body` is one
  of three strings chosen *by* `sentiment`; `reviews.body` is chosen by `rating`; `social_dms.body` and
  `community_forum_posts.body` are single constants. **So sentiment/topic classification on this corpus
  is circular or degenerate — never build it** (`OSS-129` records this so nobody re-proposes it). The
  two scenarios that survive are in EPIC-09: ticket `subject` → category (subject is drawn by a
  *separate* `weighted_choice` from `category`, so disagreement is real signal, and a regex over the
  subject gives genuine **ground truth** for an accuracy test), and classifying real dbt/Airflow error
  strings, which are the only genuinely free text in the system.
- **Timestamps are naive and containers run `TZ=UTC`**, so naive *is* UTC. Assert it once in a macro
  rather than assuming it silently.
- **`dbt source freshness` must key on `_ingested_at`, never a business timestamp.** Business dates sit
  in a fixed historical window (2025-01-01 + 360 days) and never advance, so freshness on
  `orders.created_at` would report permanently stale.
- **Stale Parquet inflates row counts.** `generate` does not clear `output/parquet/`; there are
  currently ~126 leftover `stream_*.parquet` files, which cause inflated counts and *real* orphan-FK
  failures. Cleanup is an rcd-corp operation: `rm -rf output/parquet/*/stream_*.parquet`. This is why
  the bronze row-count test is `warn` for Parquet sources and `error` elsewhere — it must discriminate a
  known artifact from an actual bug. Also stop `rcd_streamer` before trusting any count.

## Hard-won infrastructure findings (spike, 2026-12-05)

`make spike` passes **8/8** and is idempotent (two consecutive runs). Trino → Iceberg works
completely, including `MERGE INTO`, which silver/gold incremental models depend on. Measured stack:
SeaweedFS 4.57, Lakekeeper v0.15.1, Trino 476, PyIceberg 0.12.0, pandas 2.3.3. RAM with everything
up: **3,337 MiB of 7,504** (44%), Trino 1.28 of its 2.5 GiB limit — so Trino at 2.5 GB is settled and
Docker's allocation needs no raising.

- **SeaweedFS has no STS/AssumeRole.** Credential vending is impossible — every engine carries static
  keys. The Lakekeeper storage profile needs `type: s3`, `flavor: s3-compat`,
  `path-style-access: true`, **`sts-enabled: false`** (leaving it `true` fails warehouse creation when
  Lakekeeper probes), and the **in-network** endpoint `http://seaweedfs:8333`.
- **`-ip=seaweedfs` requires `-ip.bind=0.0.0.0`** — `-ip` sets both advertised and bound address, so
  without it every in-container `localhost` probe is refused forever. Health-probe the **master**
  (`:9333/cluster/status`), not S3: S3 correctly returns 403 until a request is signed, and
  `wget --spider` treats 403 as failure.
- **Lakekeeper `migrate` and `serve` are separate invocations** of the same image; `serve` against an
  unmigrated DB fails confusingly. Server bootstrap is a one-time
  `POST /management/v1/bootstrap` — treat 400/409 as already-done.
- **Lakekeeper's `remote-signing-enabled` must be `false`.** Left `true` (the default), every
  load-table response carries `s3.signer: S3V4RestSigner` and forces
  `py-io-impl: pyiceberg.io.fsspec.FsspecFileIO` on the client, because only fsspec implements that
  signer. That drags in `s3fs` and breaks PyIceberg's writer. It buys nothing here: SeaweedFS has no
  STS, so every client already holds static keys and can sign for itself.
- **SeaweedFS must be ≥ 4.x for PyIceberg writes.** On 3.80 an `aws-chunked` upload is stored with its
  HTTP chunk framing intact — the manifest Avro begins `706\r` instead of `Obj\x01`, and *neither*
  Trino nor PyIceberg can read it back. Upstream fixed this after 3.80
  ([#11766](https://github.com/seaweedfs/seaweedfs/issues/11766) accepts signed streaming uploads when
  IAM is disabled, [#11528](https://github.com/seaweedfs/seaweedfs/issues/11528) stops storing
  `aws-chunked` as a content encoding). Symptom to recognise:
  `Error processing metadata for table` from Trino while `$snapshots` still reads fine — the metadata
  JSON comes inline from Lakekeeper, so only the S3-resident Avro is corrupt.
- **File ingestion is pandas → pyarrow → PyIceberg `append()`**, decided at the Phase 0 gate and
  recorded in `docs/adr/0001-file-ingestion-commit-mechanism.md`. DuckDB is not in the stack.
- **Trino's default minimum snapshot retention is 7 days** and rejects anything shorter
  (`Retention specified (0.00d) is shorter than the minimum...`). Lower
  `iceberg.expire-snapshots.min-retention` and `iceberg.remove-orphan-files.min-retention`, with a
  comment that the values are lab-only. The `lake_maintenance` DAG depends on this.
- **SQL Server 2025 + modern JDBC default to `encrypt=true`** and reject the container's self-signed
  cert — use `encrypt=false` for the lab.

## Airflow 3 specifics

- `from airflow.dag_processing.dagbag import DagBag` — the package moved in Airflow 3 (it was
  `airflow.models` in 2.x).
- **`dag.test()` cannot run in bare pytest for an in-memory DAG.** It needs an initialised metadata DB
  (`airflow db migrate`) and the DAG present in a configured bundle, else
  `Cannot create DagRun ... because the dag is not serialized`. So tier 1 only parses and inspects DAGs;
  real execution lives in `make smoke` inside the container.
- `transform_dbt` is scheduled on the four bronze **assets**, not a cron. Asset wiring is the most
  likely thing to break silently and the least likely to be noticed — a broken outlet just means the dbt
  DAG quietly never fires, so `OSS-047`'s wiring test is the highest-value test in that epic.
- `dag_id`s are prefixed `bronze_` / `transform_` / `enrich_` / `catalog_` / `maintenance_`; every DAG
  needs `owner`, `retries`, `tags` and a non-null explicit `schedule`. Connections are provisioned
  declaratively, never by hand in the UI, and a `conn_id` allowlist test makes a missing connection fail
  in CI rather than at 3am.

### `@task.llm` (phase 9)

- The provider is **first-party**: `apache-airflow-providers-common-ai`
  (`airflow.providers.common.ai`), built on pydantic-ai. It is **not** the third-party Astronomer
  `airflow-ai-sdk`. It gives `@task.llm`, `@task.llm_branch` and `@task.agent`.
- **The decorated function returns the *prompt string*, not the answer** — the decorator makes the call.
  `output_type` takes a `Literal[...]` for classification or a Pydantic model for extraction.
- **Pydantic `output_type` classes must be defined at module scope**, or XCom deserialization fails.
- `@task.llm_branch` picks from **downstream tasks discovered in the DAG topology**, so renaming a task
  silently changes the decision space — pin it with a structure test (`OSS-127`). A branch must never
  mutate data: branches propose, `OSS-114` disposes.
- Map with `.expand()`, but **set the spend ceiling before the first mapped task** — a `.expand()` over
  a few thousand rows is the obvious way to spend real money by accident on a `demo`-scale lab.

## Agents (phases 7–8, retrieval in phase 10)

**The guardrails are the real work, not the prompt.** The analyst agent's `validate` node is a security
boundary: single `SELECT` only, `iceberg.gold` only, `LIMIT` injected when absent, `EXPLAIN` run with
failures fed back to `draft_sql` under a bounded retry. Rejection happens **before** execution, never by
inspecting results after. Statement-splitting (`;`) and CTE-wrapped writes are the obvious bypasses.

Client-side checks are bypassable by a sufficiently confused model, so the backstop is server-side: a
read-only Trino user scoped to `iceberg.gold` with statement timeout and max-scanned-bytes caps
enforced by the server, configured as files in the repo and built **before** the agent can issue a query.

Schema grounding comes from OpenMetadata column descriptions, not raw DDL — which is why `OSS-079`
requires real descriptions on every gold column. Thin descriptions degrade text-to-SQL quality in a way
that looks like a bad model rather than bad metadata.

The copilot agent proposes and a human merges: it never writes to the lake, never edits outside `dbt/`,
never commits to `main` and never merges its own PR. It must distinguish `warn` from `error` — the
benign anomalies warn on every run, and an agent that "fixes" them would quietly destroy the triage work
that makes the suite trustworthy. Patches that weaken a `relationships` or uniqueness test are refused
outright; those tests are the platform's only integrity guarantee.

### Runbook RAG (phase 10)

**The corpus is already written** — the spike findings below, the 14 source facts above, and every
"Watch out" block in the backlog. EPIC-10 restructures them into `docs/runbooks/*.md` with YAML
front-matter (`id`, `component`, `severity`, and **`symptoms` as exact error strings**); it does not
invent content. That is why the epic is cheap relative to its value.

- **Retrieval is hybrid, not pure vector.** The phase-9 failure classification supplies `component` and
  `category` as metadata filters applied **before** the vector search, plus an exact-substring boost on
  `symptoms`. Pure similarity over short error strings is unreliable — filtering is what makes retrieval
  land on the right runbook instead of the most lexically similar one.
- Chunking is **section-aware**: a chunk straddling "Root cause" and "Fix" retrieves as neither.
  Ingestion is keyed by content hash, so unchanged runbooks are not re-embedded.
- **`benign_warn` short-circuits the copilot before `propose_patch`** (`OSS-137`). This is the epic's
  safety property: benign anomalies warn on *every* run, so without it the copilot opens patches forever
  against expected behaviour.
- Answers must cite runbook ids; empty retrieval must say so rather than improvise. **Score retrieval
  separately from generation** (hit@k) — a good answer sourced from the wrong runbook is a failure that
  end-to-end generation metrics happily hide. Fabricated runbook ids are the characteristic
  hallucination here; test for them explicitly.

## Conventions

- Story IDs `OSS-NNN`, allocated in blocks of 10 per epic, never reused.
- Points are Fibonacci and measure **uncertainty, not hours**. Anything at 13 is split before pickup.
- Keep scope: **out** are the OTel zone (`ops_mart` was dropped with it), JSON/JSONL ingestion,
  `standard`/`loadtest` profiles, and `stream`-mode operation. Each is a deliberate *Open item* in the
  plan — build the seam, not the feature (e.g. `OSS-050` makes silver load semantics switchable from
  `snapshot` to `append` via dbt `meta`, without shipping `stream` support).
- Anything click-built is lost work: Superset dashboards export to YAML, OpenMetadata ingestion is
  declarative YAML, admin bootstraps are scripted.
