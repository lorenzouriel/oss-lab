# Trino Iceberg Connector

> **Purpose**: Catalog types, format-version support, S3 filesystem properties, per-catalog capability limits, key defaults
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

The Iceberg connector reads and writes Iceberg tables through a metastore/catalog and a Trino-native filesystem. The Iceberg format spec itself is owned by [lakehouse iceberg-v3](../../lakehouse/concepts/iceberg-v3.md); catalog comparison by [lakehouse catalog-wars](../../lakehouse/concepts/catalog-wars.md). This file covers only what Trino does.

## Format Versions

- Docs: "The connector supports Apache Iceberg table spec versions 1 and 2. **Support for format version 3 is experimental.**"
- `format_version` table property accepts `1`, `2`, `3`; **defaults to `2`**. v2 is required for row-level deletes. On v3, row-level updates/deletes use deletion vectors; `add_files` and `add_files_from_table` are **not supported** on v3; writing to encrypted tables is not supported; `VARIANT` columns require v3.
- There is **no `iceberg.format-version` catalog property**. Set the table property at CREATE or `ALTER TABLE t SET PROPERTIES format_version = 2;`.
- Lab default: stay on v2 unless a `VARIANT` column is required. Whether Flink/pyiceberg can write v3 is not covered by the Trino sources (unverified).

## Catalog Types

`iceberg.catalog.type` values: `hive_metastore` (default), `glue`, `jdbc`, `rest`, `nessie`, `snowflake`. Must be set in every Iceberg catalog file. There is no `hadoop`/`filesystem`/`memory` type.

| Type | Key properties | Documented capability note |
|------|----------------|----------------------------|
| `rest` | `iceberg.rest-catalog.uri` (required), `.prefix`, `.warehouse`, `.security` | Supports view management (Iceberg View spec); no materialized views |
| `nessie` | `iceberg.nessie-catalog.uri` (required), `.ref` (default `main`), `.default-warehouse-dir` | "does not support view management or materialized view management" |
| `jdbc` | `iceberg.jdbc-catalog.*` | No materialized views |
| `snowflake` | see metastores docs | No view or materialized view management |

There is **no per-catalog-type feature matrix** in the docs; capability is one prose sentence per type. Materialized views are unavailable on both `rest` and `nessie`.

Nessie route choice (lab): both work for Nessie. Recommended `rest`, because dbt-trino incremental temp relations default to views and only `rest` provides views. From Trino's Nessie smoke test: `MERGE` and `ALTER TABLE EXECUTE` work on `type=nessie`; `register_table`/`unregister_table` and `RENAME SCHEMA` do not. Trino cannot create Nessie branches/tags (per Nessie docs: use the Nessie CLI).

## S3 Filesystem

| Property | Notes |
|----------|-------|
| `fs.s3.enabled` | **Required; defaults to `false`**. Current name in Trino 481-484 docs |
| `s3.endpoint` | S3 endpoint URL |
| `s3.region` | AWS SDK region; any value for S3-compatible stores (`us-east-1` conventional) |
| `s3.path-style-access` | Set `true` for S3-compatible stores |
| `s3.aws-access-key` / `s3.aws-secret-key` | Static credentials |
| `s3.expect-continue-enabled` | Default `true`; set `false` for stores that reject the handshake |
| `s3.chunked-encoding-enabled` | Default `true`; set `false` for stores without `aws-chunked` support |

- Docs 460-480 say `fs.native-s3.enabled`; docs 481-484 say `fs.s3.enabled`. Source keeps the old name as a `@LegacyConfig` alias, so old recipes may still work but are the dated spelling and are absent from 484 docs. Nearly every blog recipe, and Nessie's own docs, show the old flag.
- Legacy S3 (`fs.hadoop.enabled` + `hive.s3.*`): "That legacy support has been removed." Mapping: `hive.s3.aws-access-key` -> `s3.aws-access-key`, `hive.s3.endpoint` -> `s3.endpoint`, `hive.s3.path-style-access` -> `s3.path-style-access`, etc.
- Compatibility caveat from docs: "only AWS S3 and MinIO are tested for compatibility." SeaweedFS is not in the tested set (lab inference: verify it empirically).

## Key Defaults

| Property | Default |
|----------|---------|
| `iceberg.file-format` | `PARQUET` |
| `iceberg.compression-codec` | `ZSTD` |
| `iceberg.target-max-file-size` | `1GB` |
| `iceberg.register-table-procedure.enabled` | `false` |
| `iceberg.add-files-procedure.enabled` | `false` |
| `iceberg.expire-snapshots.min-retention` | `7d` |
| `iceberg.remove-orphan-files.min-retention` | `7d` |
| `iceberg.sorted-writing-enabled` | `true` |

`iceberg.sorted-writing.local-staging-path` is unset by default; unset means the target storage (e.g. S3) is used for staging sorted writes, "which can be inefficient".

## Common Mistakes

### Wrong

```properties
fs.native-s3.enabled=true      # dated spelling from blog recipes
hive.s3.endpoint=http://seaweedfs:8333   # legacy, removed
iceberg.format-version=3       # no such property
```

### Correct

```properties
fs.s3.enabled=true
s3.endpoint=http://seaweedfs:8333
```
```sql
CREATE TABLE t (id BIGINT) WITH (format_version = 2);
```

## Related

- [catalog-configuration](../patterns/catalog-configuration.md)
- [table-maintenance](../patterns/table-maintenance.md)
- [lakehouse iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
- [nessie](../../nessie/index.md)
