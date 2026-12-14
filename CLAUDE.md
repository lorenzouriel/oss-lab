# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## State: infrastructure running, data path proven, no pipelines yet

[PLAN.md](PLAN.md) (PRD v1.0, 2026-12-12) is the design authority. Four stacks run locally on this
machine: infrastructure (Traefik, SeaweedFS), analytics (Trino), ingestion (Kafka, Kafka Connect)
and observability (Prometheus, Loki, Tempo, Grafana). `make verify-catalog` is the Phase 2 gate and
passes 6/6; Trino has proven CREATE/INSERT/MERGE/SELECT on Iceberg over SeaweedFS.

Telemetry runs end to end: Collector -> Kafka -> `otel-sink` -> Iceberg Bronze, queryable in Trino.
`make verify-telemetry` is that gate.

Still unwritten: OpenMetadata (governance), the dbt runner, every Debezium connector definition, the
CDC/Mongo/file ingestion modules, and all DAGs and dbt models.

This is a **restart**. `dev` deleted the previous architecture's whole tree — the old `CLAUDE.md`,
an 11-epic / 103-story backlog (`docs/tasks/`), ADRs, and a working `infra/` slice. `main` still
points at it (`git merge-base main dev` = `961b566`; `main` is an ancestor of `dev`, so a merge
fast-forwards and removes 1117 files, 1095 of them a `.claude/` plugin tree).

| Want | Read |
|---|---|
| Scope, architecture, phases, acceptance criteria | [PLAN.md](PLAN.md) |
| The old stack's design, backlog and 14 source facts | `git show main:CLAUDE.md`, `main:docs/` |
| Code that passed the Phase 0 cross-engine write gate | `git show f9f4359:infra/` (`spike.py`, `bootstrap.py`, `compose.core.yml`, Trino + SeaweedFS config) |

The old design is **not** the current one — it used Lakekeeper as the Iceberg catalog, dbt-trino as
the only writer, and no CDC. PLAN.md replaces all three. Mine history for facts, not for decisions.

## Commands

```bash
make help                 # every target
make preflight            # docker, compose, .env, cpu/mem/disk
make env                  # .env from .env.example (then fill it in)
make networks             # the six external networks; `up` depends on it
make hosts                # hosts-file lines for *.rcd.test, from LAKEHOUSE_VM_IP
make up-<stack>           # also down-/logs-/config-<stack>
make up / down / ps       # all stacks, down in reverse
```

Stacks: `infrastructure ingestion processing analytics governance observability`.
`make config-<stack>` is the cheap check — it renders a stack without starting it, and is how to
verify a Compose edit. There is no test suite yet; the old project's four-tier strategy is in
`main:CLAUDE.md` if it gets revived.

## Layout and the two rules that generate it

```
docker/<area>/docker-compose.yml   one stack per area, deployed independently
config/<area>/<service>/           same area names; a stack mounts config/<its own area>/
dbt/models/bronze/<source>/        7 source systems
dbt/models/{silver,gold}/<domain>/ 8 business domains
ingestion/{cdc,mongodb,files,telemetry,common}/
```

| Rule | Consequence |
|---|---|
| Image tags and every credential live only in `.env` | Compose files carry `${VAR}`; `.env.example` is the version matrix. Never pin an image inline. |
| Networks are `external`, created by `make networks` | Stacks start/stop in any order. A new stack joins `rcd-backbone` plus its own, nothing more. |

Bronze folders follow source systems, Silver/Gold follow domains, because Bronze is per-source raw
history and Silver is where sources get conformed into domain entities (PLAN.md 3.1, 4.2).

`docker/observability/` is a sixth stack not in PLAN.md 11.4 — Phase 6 operates it apart from the
data path. The OTel Collector is the exception: its config sits under `config/ingestion/` because
`docker/ingestion` runs it (it feeds Kafka *and* the backends, PLAN.md 5.5).

## Architecture

```
Postgres (16) ─ Debezium ─┐
SQL Server (9) ─ Debezium ─┤
MongoDB (13) ─ watermark ──┼─▶ Kafka ─▶ ingestion services ─▶ Bronze ─┐
Parquet(6)/CSV(3)/XLSX(2) ─┤   (files bypass Kafka)                   │ dbt on DuckDB
OTel logs/traces/metrics ──┘                                          ▼
                                   Iceberg on SeaweedFS  ◀── Silver ─▶ Gold
                                   + SeaweedFS Iceberg REST Catalog        │
Airflow schedules everything · OpenMetadata ingests lineage · Trino ─▶ Superset
OTel Collector also ─▶ Prometheus / Loki / Tempo ─▶ Grafana (operational, not BI)
```

Four distinctions the stack breaks if conflated:

| Not the same thing | Why it matters |
|---|---|
| Iceberg REST Catalog ≠ OpenMetadata | The catalog is what engines commit to; OpenMetadata is governance/lineage. Both are required (PLAN.md 6.3, 10). |
| Airflow ≠ CDC reader | Debezium reads the logs continuously; Airflow only schedules downstream processing in 15-min windows (PLAN.md 5.2). |
| Grafana ≠ Superset | Operational telemetry vs business BI, deliberately separate backends (PLAN.md 9.3). |
| 15-min cadence ≠ freshness SLA | It's a schedule; freshness targets are still undefined (PLAN.md 5.1, 20). |

Writes land in Iceberg **before** Kafka offsets are committed, every write is idempotent and
replayable, and Bronze preserves `op`/source PK/LSN/txId/source + ingest timestamps. These are the
ingestion invariants (PLAN.md 4.3, 5.2) — see [ingestion/README.md](ingestion/README.md).

## Environment ceilings

| Fact | Source |
|---|---|
| Docker sees **7.33 GiB**, not the host's 30 GiB. `free` tells you nothing useful; `make preflight` prints both. | verified 2026-12-12 |
| **SeaweedFS ≥ 4.57.** 3.80 stored `aws-chunked` uploads with HTTP chunk framing intact — manifest Avro began `706\r` instead of `Obj\x01` and nothing could read it. Upgrading was the entire fix. | Phase 0 gate, `f9f4359` |
| SeaweedFS has **no STS/AssumeRole**, so every engine carries static keys; S3 clients need path-style access and `use_ssl false`. | `f9f4359` |
| Trino's minimum snapshot retention is **7 days** and it rejects anything shorter; lower `iceberg.expire-snapshots.min-retention` / `remove-orphan-files.min-retention` for the lab only. | `f9f4359:infra/config/trino-iceberg.properties` |
| DuckDB's `iceberg` extension defaults to `oauth2` and fails instantly against an unsecured catalog — needs `AUTHORIZATION_TYPE 'none'`. | `f9f4359` |
| Trino is ready at `"starting":false`, not when `/v1/info` answers. | `f9f4359:infra/scripts/wait_for_trino.sh` |
| SeaweedFS `-ip=<name>` also binds, so it needs `-ip.bind=0.0.0.0`; health-probe the master `:9333/cluster/status`, never S3 (S3 returns 403 until signed). | `f9f4359` |
| SQL Server 2025 + modern JDBC default to `encrypt=true` and reject the container's self-signed cert — `encrypt=false` in the lab. | `f9f4359` |
| `weed mini` runs master, volume, filer, S3, Iceberg REST and the admin UI in one process; `-bucket` and `-tableBucket=name:ICEBERG` pre-create buckets, so no bootstrap script is needed. | verified 2026-12-13 |
| The catalog takes **two** auth schemes: SigV4 (Trino, Spark) and OAuth2 `client_credentials` at `POST /v1/oauth/tokens` with the S3 keys as client id/secret (DuckDB). Basic auth is refused with 403. | verified 2026-12-13 |
| `LoadTableResult` puts `metadata-location` at the **top level**, not inside `metadata`. | verified 2026-12-13 |
| Debezium Connect OOM-loops at `mem_limit: 1g` (27 restarts) — it scans ~15 bundled connectors at boot. Needs 2g with `KAFKA_HEAP_OPTS=-Xms256m -Xmx1g`. | verified 2026-12-13 |
| Trino's `/metrics` answers 401 without an identified user; any username works via a scrape `X-Trino-User` header while no auth plugin is set. | verified 2026-12-13 |
| Apache2 holds `:80` on this host, so Traefik's web entrypoint publishes on `${TRAEFIK_HTTP_PORT}` (8080). | verified 2026-12-13 |
| rcd-corp already owns the container names `rcd_prometheus`, `rcd_grafana`, `rcd_loki`, `rcd_tempo`; ours are `rcd_lake_*`. | verified 2026-12-13 |
| Airflow 3 has **no `airflow users create`** - SimpleAuthManager is the default auth manager and users come from `core.simple_auth_manager_users` (`name:role`), with passwords in `core.simple_auth_manager_passwords_file`. Seed that file to control the password instead of letting it be generated. | verified 2026-12-13 |
| Airflow 3 needs **four** services: `api-server` (was webserver), `scheduler`, `dag-processor` and `triggerer`. Omit the triggerer and a deferrable operator parks in `deferred` forever with no error - the health panel shows a null triggerer heartbeat. | verified 2026-12-14 |
| `root` cannot run the `airflow` CLI in `apache/airflow` (the venv belongs to uid 50000), and a fresh named volume is root-owned - so a separate non-airflow container has to chown it before init can write. | verified 2026-12-13 |
| `apache/superset` ships **no database drivers at all**, not even `psycopg2` for its own metadata DB. Building a derived image that installs them is the supported path - see `docker/analytics/superset.Dockerfile`. Its venv is `/app/.venv`, so install with `/app/.venv/bin/pip`. | verified 2026-12-13 |
| Collector config: **quote every `${env:...}`**. Unquoted, `brokers: [${env:...}]` expands to `[kafka:9092]`, which YAML reads as a map inside a sequence - the error is the unhelpful `retrieved value (type=string) cannot be used as a Conf`. | verified 2026-12-13 |
| The Kafka exporter **requires** `protocol_version`, and Kafka 4.x refuses clients below 2.1 - so the README's `2.0.0` example will not do; we use `3.6.0`. | verified 2026-12-13 |
| `prometheusremotewrite` needs `--web.enable-remote-write-receiver` on Prometheus; without it metrics are dropped at the receiver. | verified 2026-12-13 |
| Loki indexes **only** `service_name` from OTLP by default; other resource attributes arrive as structured metadata, so they must be filtered after the stream selector (`{service_name=~".+"} \| rcd_probe="x"`), not inside it. Promote one with `limits_config.otlp_config` if it needs indexing. | verified 2026-12-13 |
| PyIceberg reaches the catalog with `credential="<access-key>:<secret-key>"`, which runs the same OAuth2 grant Trino does not use (Trino signs SigV4). Also needs `s3.force-virtual-addressing: false`. | verified 2026-12-13 |
| `.env` shipped `seaweedfs-s3` hostnames from the abandoned four-container split. Trino hid it by hardcoding `seaweedfs` in its catalog file; the first service to read `ICEBERG_REST_URI` failed on DNS. Service name is **`seaweedfs`**. | verified 2026-12-13 |
| Every router answers on `<svc>.localhost` as well as `<svc>.${BASE_DOMAIN}`. `*.localhost` resolves to loopback with no hosts file, so the UIs work without sudo; `.rcd.test` still needs `/etc/hosts`. | verified 2026-12-14 |
| Trino behind a proxy needs `http-server.process-forwarded=true`, or every proxied request gets **406 "Server configuration does not allow processing of the X-Forwarded-For header"** and the Web UI is unreachable. `config/analytics/trino/config.properties` carries the image defaults plus that line. | verified 2026-12-14 |
| Traefik's Docker provider ignores a container whose healthcheck is still `starting`, so a route 404s for the first ~45s after a recreate. Not a config error - wait for healthy. | verified 2026-12-14 |

This working tree was destroyed twice by `git clean -fdx` before the restart. Never run or suggest
it here, and commit a scaffold the moment it exists.

## Resolve before writing Phase 2+ code

PLAN.md 18 and 20 are the open-item lists. Four are load-bearing enough to block work:

| Open item | Why it blocks |
|---|---|
| **CDC vs an append-only source.** PLAN.md 3.2–3.3 specify Debezium, but the pre-restart record says the rcd-corp generator is whole-table replace with no PK, FK or index anywhere (`pandas.to_sql`), so there are no updates to capture and a re-generate reads as a delete+insert storm. Re-verify against rcd-corp, then make it an ADR. | decides whether Kafka/Connect/Debezium is the right spine at all |
| **SeaweedFS's built-in Iceberg REST Catalog** replaces Lakekeeper on paper only; it is unproven here. The old stack's working catalog config is in history. | everything commits through it |
| **dbt-duckdb → Iceberg REST** needs table creation, incremental writes, schema evolution and concurrent commits proven (PLAN.md 7.3). [config/processing/dbt/profiles.yml.example](config/processing/dbt/profiles.yml.example) leaves the `attach` block commented for this reason. | Silver/Gold depend on it |
| **Version matrix** (SeaweedFS, Iceberg, Trino, DuckDB) and VM sizing. | half of `.env.example`'s image vars are empty by design |

Also unsettled by the restart: PLAN.md 7.1 names DuckDB for file ingestion, while `961b566`
("pandas replaces DuckDB for file ingestion") decided otherwise under the old architecture.

## Source-data traps

The sources are the sibling project `~/Workspace/Projects/labs/rcd-corp` (`output/{csv,xlsx,parquet}`
plus its Postgres/SQL Server/Mongo containers). It is **read-only in both directions** — never write
to its databases or files. The pre-restart list of 14 numbered source facts is in `main:CLAUDE.md`;
re-verify before relying on any. The ones that most change the code:

- **Dedup on business keys, never `id`** — e.g. `attendance (employee_id, date)`,
  `fx_rates (date, from_currency, to_currency)`, `products (sku)`.
- **Never invert an FX rate.** Each pair is an independent random walk; join on exact
  `(date, from_currency, to_currency)`. Every calendar day is covered, so no gap-filling.
- **Read CSV/XLSX as all-varchar** and cast in Silver; XLSX rewrites drift dtypes in the stored file.
- **Mongo: join on `id` (UUID string), never `_id`**; dates are ISO-8601 strings.
- **Several pseudo-FK columns join to nothing** (`stock_movements.reference_id`,
  `web_sessions.utm_campaign`, `expenses.department`, …) — document, never `relationships`-test.
- **`dbt source freshness` must key on `_ingested_at`**; business dates sit in a fixed historical
  window and never advance.
- **Free-text fields are templated from the label they'd be classified against**, so sentiment/topic
  classification on this corpus is circular — don't build it.
