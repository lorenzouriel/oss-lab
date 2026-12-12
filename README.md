# RCD Commerce Lakehouse

Open-source Iceberg Lakehouse for the RCD Commerce ecosystem: 55 datasets across
seven source systems, landed in Bronze, conformed in Silver, served from Gold
through Trino and Superset. One Linux VM on Proxmox, Docker Compose, no
Kubernetes.

Full requirements: [PLAN.md](PLAN.md). This README is the map of the repository.

## Layout

| Path | Content |
|---|---|
| [docker/](docker/) | one Compose stack per layer — infrastructure, ingestion, processing, analytics, governance, observability |
| [config/](config/) | service configuration, grouped by the same areas as `docker/` |
| [dags/](dags/) | Airflow DAGs |
| [dbt/](dbt/) | dbt project — Bronze sources, Silver and Gold models by domain |
| [ingestion/](ingestion/) | Python ingestion services — CDC, MongoDB, files, telemetry |
| [scripts/](scripts/) | preflight, network creation, hosts entries |
| [docs/](docs/) | ADRs and runbooks |
| `data/` | local volumes and file landing zones (gitignored) |
| `secrets/` | local credential material (gitignored) |

## Stack

| Layer | Technology |
|---|---|
| Proxy / TLS | Traefik |
| Object storage | SeaweedFS |
| Table format / catalog | Apache Iceberg + SeaweedFS Iceberg REST Catalog |
| CDC | Debezium on Kafka Connect, Apache Kafka |
| Orchestration | Apache Airflow |
| Transformation | dbt on DuckDB |
| Query | Trino |
| BI | Apache Superset |
| Governance | OpenMetadata |
| Observability | OTel Collector, Prometheus, Grafana, Loki, Tempo |

## Getting started

```bash
make preflight          # docker, compose, cpu/memory/disk
make env                # .env from .env.example, then fill it in
make networks           # the six shared external networks
make hosts              # hosts-file entries for *.rcd.test
make up-infrastructure  # Traefik (SeaweedFS lands in Phase 2)
```

`make help` lists every target. Each stack also has `down-<stack>`,
`logs-<stack>` and `config-<stack>`.

## Where the build is

| Phase | Scope | State |
|---|---|---|
| 1 | VM, repository, networks, Traefik, hostnames, storage | structure in place |
| 2 | SeaweedFS, Iceberg REST Catalog, Kafka, Connect, Trino | not started |
| 3 | CDC, MongoDB, file and telemetry ingestion | not started |
| 4 | Airflow, dbt/DuckDB, Silver and Gold, quality tests | not started |
| 5 | Superset, OpenMetadata, lineage, dashboards | not started |
| 6 | Observability stack, backup and restore | not started |
| 7 | Remaining datasets, retention policies | not started |

Before Phase 2 writes a line of Compose, PLAN.md 18 and 20 need answers: the
version matrix (SeaweedFS, Iceberg, Trino, DuckDB), Debezium against SQL Server
2025, and the VM's real capacity — Docker on this host currently sees 7.33 GiB,
not the 30 GiB the host reports.
