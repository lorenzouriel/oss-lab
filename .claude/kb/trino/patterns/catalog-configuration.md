# Catalog Configuration

> **Purpose**: Iceberg catalog files (REST and native Nessie) with S3-compatible storage, plus Postgres, SQL Server, MongoDB catalogs
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

A catalog is a properties file in the Trino config directory; the file name is the catalog name (`/etc/trino/catalog/lake.properties` -> `lake`). Lab shape: Iceberg on an S3-compatible store (SeaweedFS) with Nessie as catalog via `iceberg.catalog.type=rest`. Confidence is 0.90, not 0.95: the Nessie REST endpoint shape comes from projectnessie.org (not Trino docs), and SeaweedFS is not in Trino's tested-storage set (AWS S3 and MinIO only); the `http://seaweedfs:8333` endpoint is a lab convention, not documented by Trino.

## The Pattern

```properties
# ============================================================
# lake.properties - Iceberg via Nessie REST (recommended)
# ============================================================
connector.name=iceberg
iceberg.catalog.type=rest
iceberg.rest-catalog.uri=http://nessie:19120/iceberg
iceberg.rest-catalog.prefix=main
iceberg.rest-catalog.security=NONE

# S3 filesystem: this line is REQUIRED (defaults to false).
# fs.s3.enabled: the 481-484 docs carry this name; 460-480 docs say fs.native-s3.enabled
# (verified by comparing published doc versions). No release note names the renaming PR.
# Old name still works as a @LegacyConfig alias. hive.s3.* is removed (481 release notes).
fs.s3.enabled=true
s3.endpoint=http://seaweedfs:8333
s3.region=us-east-1
s3.path-style-access=true
s3.aws-access-key=<access-key>
s3.aws-secret-key=<secret-key>

iceberg.file-format=PARQUET
iceberg.compression-codec=ZSTD
```

```properties
# ============================================================
# lake.properties - Iceberg via native Nessie client (alternative)
# ============================================================
connector.name=iceberg
iceberg.catalog.type=nessie
iceberg.nessie-catalog.uri=http://nessie:19120/api/v2
iceberg.nessie-catalog.ref=main
iceberg.nessie-catalog.default-warehouse-dir=s3://warehouse

fs.s3.enabled=true
s3.endpoint=http://seaweedfs:8333
s3.region=us-east-1
s3.path-style-access=true
s3.aws-access-key=<access-key>
s3.aws-secret-key=<secret-key>
```

```properties
# ============================================================
# Lab-only: lower min-retention so short maintenance is allowed
# (defaults are 7d; see table-maintenance.md)
# ============================================================
iceberg.expire-snapshots.min-retention=1h
iceberg.remove-orphan-files.min-retention=1h
```

```properties
# ============================================================
# pg.properties - PostgreSQL (unprefixed JDBC keys)
# ============================================================
connector.name=postgresql
connection-url=jdbc:postgresql://example.net:5432/database
connection-user=root
connection-password=secret

# ============================================================
# mssql.properties - SQL Server
# ============================================================
connector.name=sqlserver
connection-url=jdbc:sqlserver://<host>:<port>;databaseName=<databaseName>;encrypt=false
connection-user=root
connection-password=secret

# ============================================================
# mongo.properties - MongoDB (prefixed key, required, no default)
# ============================================================
connector.name=mongodb
mongodb.connection-url=mongodb://user:password@example.net:27017/
```

## Optional S3-Compatible Store Switches

| Property | Default | Use |
|----------|---------|-----|
| `s3.expect-continue-enabled` | `true` | Set `false` if the store rejects the handshake |
| `s3.chunked-encoding-enabled` | `true` | Set `false` if the store lacks `aws-chunked` support |

Whether SeaweedFS needs either is not covered by the notes (unverified).

## Native vs REST

| Concern | `rest` | `nessie` |
|---------|--------|----------|
| Views (needed by dbt-trino temp relations) | Yes | No |
| Materialized views | No | No |
| Ref selection | `iceberg.rest-catalog.prefix` | `iceberg.nessie-catalog.ref` |
| `register_table` / `RENAME SCHEMA` | not stated in notes | Not supported (Trino smoke test) |

Trino cannot create Nessie branches or tags; use the Nessie CLI. See [nessie](../../nessie/index.md).

## Common Mistakes

### Wrong

```properties
fs.native-s3.enabled=true     # dated; absent from 484 docs
hive.s3.endpoint=...          # legacy support removed
# (no fs.s3.* line at all)    # S3 stays disabled: default is false
```

### Correct

```properties
fs.s3.enabled=true
s3.endpoint=http://seaweedfs:8333
s3.path-style-access=true
```

Also: Mongo uses `mongodb.connection-url`; Postgres/SQL Server use `connection-url`. Do not mix the two spellings.

## Quick Reference

| Need | Property |
|------|----------|
| Catalog type | `iceberg.catalog.type` (rest, nessie, ...) |
| Enable S3 | `fs.s3.enabled=true` |
| Path-style | `s3.path-style-access=true` |
| Pushdown stats | `ANALYZE` in the source DB |

## Related

- [iceberg-connector](../concepts/iceberg-connector.md)
- [federation](../concepts/federation.md)
- [seaweedfs](../../seaweedfs/index.md)
- [nessie](../../nessie/index.md)
