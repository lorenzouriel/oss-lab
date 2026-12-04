# ClickHouse Quick Reference

> **Purpose**: Fast lookup — verified numbers, settings, system tables, integrations
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Verified Numbers

| Item | Value | Note |
|------|-------|------|
| `index_granularity` | 8192 | Default; one index mark per granule |
| `parts_to_delay_insert` | 1000 | Per partition; INSERTs slowed above this |
| `parts_to_throw_insert` | 3000 | Per partition; was 300 before 23.6 |
| `kafka_flush_interval_ms` | 7500 ms | Default (inherits `stream_flush_interval_ms`) |
| `kafka_num_consumers` | 1 | Cluster total must not exceed topic partitions |
| `max_server_memory_usage_to_ram_ratio` | 0.9 | Server setting |
| `max_server_memory_usage` | 0 | No explicit cap (ratio still applies) |
| `max_memory_usage` | 0 | Unlimited per query |
| `LowCardinality` | < 10k good, > 100k worse | No docs guidance between; prefer over `Enum` for strings |
| Insert batch | >= 1,000 rows, ideally 10k-100k | About one sync insert per second |

## Engine Chooser

| Need | Engine |
|------|--------|
| Raw events | `MergeTree` |
| Dedup/upsert (eventual) | `ReplacingMergeTree(ver)` + `FINAL` or `GROUP BY` |
| Simple counters | `SummingMergeTree` |
| Rollups with uniq/quantiles | `AggregatingMergeTree` |
| Discard raw, keep MV output | `Null` |
| Read from Kafka | `Kafka` (consuming stream, via MV only) |

## Kafka + Avro Settings

| Setting | Kind |
|---------|------|
| `kafka_format = 'AvroConfluent'` | Kafka engine |
| `format_avro_schema_registry_url` | **Format** setting, not on the Kafka engine page |
| `kafka_handle_error_mode = 'stream'` | Required for `_error` / `_raw_message` |
| `kafka_schema_registry_skip_bytes` | 0-255, if payload prefix differs |

## System Tables

| Table | Use |
|-------|-----|
| `system.parts` | Part count per partition |
| `system.mutations` | ALTER rewrite progress, `latest_fail_reason` |
| `system.kafka_consumers` | Assignments, offsets, exceptions, rebalances (no lag) |
| `system.query_log` | Per-query stats (default-on status UNVERIFIED) |
| `system.view_refreshes` | Refreshable MV status |
| `system.merge_tree_settings` | Authoritative defaults for your version |

## Ops and Integrations

| Item | Value |
|------|-------|
| Image | `clickhouse/clickhouse-server` |
| Ports | 8123 HTTP, 9000 native (9009 not in Docker docs: UNVERIFIED) |
| No-auth lab switch | `CLICKHOUSE_SKIP_USER_SETUP=1` |
| Grafana plugin | `grafana-clickhouse-datasource` (Grafana Labs, Apache-2.0; not documented as "official") |
| Superset | `clickhouse-connect>=1.8.0,<2.0`, `clickhousedb://`, HTTP 8123 only; `clickhouse-sqlalchemy` is "(Legacy)" |
| Licence | Apache-2.0 |

## Version Gates

| Feature | Version |
|---------|---------|
| Refreshable MVs production ready | 24.10 |
| Direct Iceberg writes (`allow_insert_into_iceberg`) | 25.7; Beta in 26.2 |
| Iceberg equality deletes | 25.8 |
| `allow_experimental_database_iceberg` required | before 25.8 |
| `DataLakeCatalog` Iceberg enabled by default | 26.12 (else `SET allow_database_iceberg = 1`) |

## Unverified (do not rely on)

`max_parts_in_total` default; `ttl_only_drop_parts` / `merge_with_ttl_timeout` defaults; Grafana `$__fromTime`/`$__toTime`; MV ordering across several MVs on one insert; catalog-mediated Iceberg writes; Kafka lag from ClickHouse alone.

## Related

- [index.md](index.md)
- [kafka-ingestion](patterns/kafka-ingestion.md)
