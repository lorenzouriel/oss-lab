# Compose stacks

Each folder is an independently deployable stack (PLAN.md 11.4). Run them with
`make up-<stack>` / `make down-<stack>` from the repository root.

| Stack | Services | Phase | State |
|---|---|---|---|
| `infrastructure` | Traefik, SeaweedFS (master, volume, filer, S3 + Iceberg REST) | 1-2 | Traefik defined; SeaweedFS pending |
| `ingestion` | Kafka, Kafka Connect/Debezium, OTel Collector, ingestion services | 2-3 | pending |
| `processing` | Airflow (+ metadata DB), dbt/DuckDB runner | 4 | pending |
| `analytics` | Trino, Superset (+ DB, Redis) | 2, 5 | pending |
| `governance` | OpenMetadata (+ DB, search) | 5 | pending |
| `observability` | Prometheus, Grafana, Loki, Tempo | 6 | pending |

`observability` is not in PLAN.md 11.4; it is split out because Phase 6 operates
it separately from the data path.

## Rules

| Rule | Why |
|---|---|
| Images are pinned only in `.env` | one place to resolve the open version matrix (PLAN.md 20) |
| A stack mounts `config/<its own area>/` | config and stack folders carry the same names |
| Networks are `external`, created by `make networks` | stacks start and stop independently (PLAN.md 11.7) |
| Only web UIs get Traefik labels; no host port publishing otherwise | Kafka, DBs and internal APIs stay private (PLAN.md 11.5, 13.3) |
| Credentials come from `.env` only | never hardcoded in Compose (PLAN.md 13.2) |
| Every stateful service declares a named volume | durable storage is a reliability requirement (PLAN.md 17.2) |
