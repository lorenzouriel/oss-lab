# Ingestion services

Python services that land raw data in Iceberg Bronze. Airflow schedules them
(PLAN.md 5.1); it never reads transaction logs itself.

| Package | Sources | Method | Cadence |
|---|---|---|---|
| `cdc/` | PostgreSQL (16), SQL Server (9) | Kafka consumer over Debezium topics | continuous capture, 15-min processing windows |
| `mongodb/` | MongoDB (13 collections) | watermark extraction + checkpoints | every 15 min |
| `files/` | Parquet (6), CSV (3), XLSX (2) | manifest + checksum change detection | every 15 min |
| `telemetry/` | OTel logs, traces, metrics (6) | Kafka consumer per signal | continuous |
| `common/` | — | Iceberg writer, checkpoint store, manifests, ingestion metadata | — |

## Non-negotiables

| Rule | Why |
|---|---|
| Commit to Iceberg before committing Kafka offsets | no silent data loss on restart (PLAN.md 5.2) |
| Every write is idempotent and replayable | retries and backfills must not duplicate rows |
| Preserve CDC `op`, source PK, LSN/txId, source and ingest timestamps | Bronze is the historical record (PLAN.md 4.3) |
| Quarantine failed files, never half-load them | file ingestion is at-least-once (PLAN.md 5.4) |
| Batch telemetry writes | small files are the main performance risk (PLAN.md 17.4) |

Dependencies stay unpinned until Phase 3 picks the Iceberg client; see PLAN.md 20.
