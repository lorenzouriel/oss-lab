# Service configuration

Grouped by area, one folder per area, matching the Compose stacks in
[../docker/](../docker/). A service's config lives under the area whose stack
bind-mounts it. Configuration is version-controlled and kept out of the images
(PLAN.md 17.1).

| Area | Service folder | Holds |
|---|---|---|
| `infrastructure/` | `traefik/` | `dynamic/` routers, middlewares and TLS config; `certs/` is gitignored |
| | `seaweedfs/` | S3 identities and buckets, filer and Iceberg REST catalog config |
| `ingestion/` | `kafka/` | broker config, topic definitions, retention |
| | `kafka-connect/connectors/` | Debezium connector JSON per source |
| | `otel-collector/` | receivers, processors, Kafka and backend exporters |
| `processing/` | `airflow/` | `airflow.cfg` overrides, connections, variables |
| | `dbt/` | `profiles.yml.example`; the real `profiles.yml` is gitignored |
| `analytics/` | `trino/catalog/` | Iceberg catalog properties (REST URI, S3 endpoint) |
| | `superset/` | `superset_config.py`, Trino database definition |
| `governance/` | `openmetadata/` | server config and ingestion workflow specs |
| `observability/` | `prometheus/` | scrape targets and alert rules |
| | `grafana/provisioning/` | datasources and operational dashboards |
| | `loki/`, `tempo/` | log and trace backend config |

The OTel Collector sits under `ingestion/` because `docker/ingestion` runs it —
it feeds Kafka as well as the observability backends (PLAN.md 5.5, 12).

No secret values in this folder. Reference `${VAR}` and define it in `.env`.
