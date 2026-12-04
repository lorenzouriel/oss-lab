# Iceberg External Read

> **Purpose**: Read Iceberg for drill-down via DataLakeCatalog/Nessie, table functions, version-gated flags, read-only stance
> **Confidence**: 0.80
> **MCP Validated**: 2026-12-03

## Overview

ClickHouse can read Iceberg through the `DataLakeCatalog` database engine against any catalog implementing the Iceberg REST specification (`catalog_type = 'rest'`), and ClickHouse ships a dedicated Nessie guide. In this lab Trino owns history and ClickHouse owns the hot path, so treat ClickHouse to Iceberg as **read-only drill-down**. Catalog-mediated writes are UNVERIFIED: no page states read-only or read-write, and every catalog example is a read.

## The Pattern

```sql
-- ============================================================
-- Version gate: pick the flag for your pinned image
-- ============================================================
-- Enabled by default from 26.12.
-- Earlier versions (or `compatibility` older than 26.12):
SET allow_database_iceberg = 1;
-- Before 25.8 (feature was experimental):
SET allow_experimental_database_iceberg = 1;
-- The generic REST docs page still shows the experimental flag in its example
-- (docs are internally inconsistent). Verify on your server:
SELECT name, value FROM system.settings WHERE name LIKE '%database_iceberg%';

-- ============================================================
-- Nessie via Iceberg REST (exact DDL from the Nessie guide)
-- ============================================================
CREATE DATABASE demo
ENGINE = DataLakeCatalog('http://nessie:19120/iceberg', 'admin', 'password')
SETTINGS catalog_type = 'rest',
         storage_endpoint = 'http://minio:9002/my-bucket',
         warehouse = 'warehouse';
-- Endpoint/credentials/bucket above are the docs' example values; substitute lab
-- values (lab storage is SeaweedFS; the docs examples use MinIO).

SHOW TABLES FROM demo;
SELECT * FROM demo.`default.taxis` LIMIT 10;   -- backticks: one namespace only by default
```

```sql
-- ============================================================
-- Table functions (path-based; read metadata files directly, no catalog)
-- ============================================================
-- icebergS3(url [, NOSIGN | access_key_id, secret_access_key [, session_token]] [, format] ...)
-- iceberg is an alias for icebergS3; also icebergAzure, icebergHDFS, icebergLocal.

-- ============================================================
-- Cache a drill-down slice locally (refreshable MV; 24.10+ production ready)
-- ============================================================
CREATE MATERIALIZED VIEW otel.drill_cache
REFRESH EVERY 1 HOUR
ENGINE = MergeTree ORDER BY ts
AS SELECT * FROM demo.`default.taxis` WHERE ...;   -- illustrative; adapt columns
```

## Version and Support Notes

- Format: v1 and v2 read; v3 partial (deletion vectors supported; manifest compaction not). Equality deletes from **25.8**; position deletes supported.
- Catalogs enabled by default: Iceberg, Unity, Glue. Hive Metastore and Paimon REST are experimental. Nessie works with Iceberg tables only.
- Namespace-aware resolution is experimental: `SET enable_table_namespaces = 1`.
- `snapshot_loading_mode` (`all`/`refs`/`auto`, default `auto`); `iceberg_timezone_for_timestamptz` default `UTC`; `iceberg_format_version` default `2`.
- **Direct writes** (not catalog-mediated): from **25.7** with `allow_insert_into_iceberg` (INSERT beta; "moved to Beta in 26.2"). The write path from this lab is unverified and not recommended; compaction needs `allow_experimental_iceberg_compaction`.
- The `Iceberg` table engine "directly interprets files stored in S3" rather than resolving through a catalog.

## Quick Reference

| Need | Use |
|------|-----|
| Browse a REST/Nessie catalog | `DataLakeCatalog` + `catalog_type='rest'` |
| One table by path | `icebergS3(...)` |
| Hot copy of a slice | Refreshable MV into MergeTree |
| Write to Iceberg | Not from this lab; use Trino (catalog-mediated ClickHouse writes UNVERIFIED) |

## Related

- [materialized-views](../concepts/materialized-views.md)
- [mergetree-engines](../concepts/mergetree-engines.md)
- [Lakehouse](../../lakehouse/index.md)
