# Ingestion services

Python services that land raw data in Iceberg Bronze. Airflow schedules them
(PLAN.md 5.1); it never reads transaction logs itself.

| Package | Sources | Method | Cadence |
|---|---|---|---|
| `cdc/` | PostgreSQL (16), SQL Server (9) | Kafka consumer over Debezium topics | continuous capture, 15-min processing windows |
| `mongodb/` | MongoDB (13 collections) | watermark extraction + checkpoints | every 15 min |
| `files/` | Parquet (6), CSV (3), XLSX (2) | manifest + checksum change detection | every 15 min |
| `telemetry/` | OTel logs, traces, metrics (6) | Kafka consumer, all three topics | continuous — **built**, `rcd_otel_sink` |
| `common/` | — | Iceberg writer, checkpoint store, manifests, ingestion metadata | — |

## Non-negotiables

| Rule | Why |
|---|---|
| Commit to Iceberg before committing Kafka offsets | no silent data loss on restart (PLAN.md 5.2) |
| Every write is idempotent and replayable | retries and backfills must not duplicate rows |
| Preserve CDC `op`, source PK, LSN/txId, source and ingest timestamps | Bronze is the historical record (PLAN.md 4.3) |
| Quarantine failed files, never half-load them | file ingestion is at-least-once (PLAN.md 5.4) |
| Batch telemetry writes | small files are the main performance risk (PLAN.md 17.4) |

## Bronze telemetry tables

| Table | One row per | Key columns |
|---|---|---|
| `bronze.otel_logs` | log record | severity, body, trace/span id, `resource_attributes`, `log_attributes` |
| `bronze.otel_traces` | span | trace/span/parent id, name, kind, status, `span_attributes` |
| `bronze.otel_metrics` | data point | metric name, `data_type`, `value_double`/`value_int`, `data_point_attributes` |

Attributes stay as JSON strings: Bronze keeps the source shape, Silver decides
what to promote to columns. Every table is partitioned by `days(_ingested_at)` —
the ingest stamp always advances, while event timestamps sit in fixed windows.

Every row carries `_source_system`, `_source_format`, `_ingested_at`,
`_batch_id`, and `_kafka_topic` / `_kafka_partition` / `_kafka_offset`. Those
three Kafka coordinates are the deduplication key: the sink is at-least-once, so
a redelivered batch lands twice in Bronze and Silver dedupes on them.

The Iceberg client is pinned in `requirements.txt`; PLAN.md 20 still owns the
final version matrix.
