# Trino Quick Reference

> **Purpose**: Fast lookup for Trino 484 - properties, procedures, gotchas
> **MCP Validated**: 2026-12-03

## Top Gotchas

| Symptom / Mistake | Fact |
|-------------------|------|
| S3 not working, old recipe | `fs.s3.enabled=true` (484). Old name `fs.native-s3.enabled`; default is `false` so the line is required |
| `hive.s3.*` ignored/fails | Legacy S3 support has been removed; use `s3.*` |
| `Retention specified (1.00d) is shorter than the minimum...` | `retention_threshold` must be >= `iceberg.*.min-retention` (default `7d`) |
| `delete_mode` / `update_mode` in WITH | Do not exist in Trino; row-level DML is merge-on-read only |
| `iceberg.format-version` | Not a property. Table property `format_version` (default 2; 3 experimental) |
| Iceberg JOIN Postgres slow | Cross-catalog joins are never pushed down |
| No pushdown on Postgres | Source has no statistics - run `ANALYZE` in Postgres |
| dbt `merge` appends duplicates | No `unique_key` -> plain `insert into ... select` |
| dbt `table_type` ignored | Not a dbt-trino config; use `properties` / `file_format` |
| Trino will not start | 484 needs Java 25 (>= 25.0.1) |

## Iceberg `iceberg.catalog.type`

`hive_metastore` (default), `glue`, `jdbc`, `rest`, `nessie`, `snowflake`.

| Type | Views | Materialized views |
|------|-------|--------------------|
| `rest` | Yes | No |
| `nessie` | No | No |

## ALTER TABLE EXECUTE

| Command | Example | Default |
|---------|---------|---------|
| `optimize` | `optimize(file_size_threshold => '128MB')` | threshold `100MB` |
| `optimize_manifests` | `optimize_manifests` | - |
| `expire_snapshots` | `expire_snapshots(retention_threshold => '7d')` | min-retention `7d` |
| `remove_orphan_files` | `remove_orphan_files(retention_threshold => '7d')` | min-retention `7d` |
| `drop_extended_stats` | `drop_extended_stats` | - |
| `rollback_to_snapshot` | `rollback_to_snapshot(<snapshot_id>)` | - |

## Memory (defaults)

| Property | Default |
|----------|---------|
| `query.max-memory-per-node` | 30% of max heap |
| `query.max-memory` | `20GB` |
| `query.max-total-memory` | `query.max-memory * 2` |
| `memory.heap-headroom-per-node` | 30% of max heap |
| `spill-enabled` | `false` (spill is "legacy") |

Invariants: per-node + headroom < max heap; `max-total-memory` > `max-memory`. `-Xmx` at 70-85% of available memory.

## Pushdown

| Source | Join | Limit / Top-N | Aggregate |
|--------|------|---------------|-----------|
| PostgreSQL | Yes (same catalog only) | Yes | Yes |
| SQL Server | Yes (same catalog only) | Yes | Yes |
| MongoDB | Not documented | Not documented | Not documented |

## Metadata Tables (quote the name)

`"t$snapshots"`, `$history`, `$files`, `$manifests`, `$all_manifests`, `$partitions`, `$properties`, `$metadata_log_entries`, `$entries`, `$all_entries`, `$refs`.

## dbt-trino

`incremental_strategy`: `append`, `merge`, `delete+insert`, `microbatch`. Properties values are raw SQL: `"format": "'PARQUET'"`. Gold = `table`, never `materialized_view` (unavailable on Nessie/REST).

## Related

- [index.md](index.md)
- [patterns/table-maintenance.md](patterns/table-maintenance.md)
