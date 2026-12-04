# Nessie Quick Reference

> **Purpose**: Fast lookup for Nessie 0.110.1 -- endpoints, ports, versions, per-engine one-liners, traps
> **MCP Validated**: 2026-12-03

## Server

| Item | Value |
|------|-------|
| Version / licence | 0.110.1 (2026-11-21), Apache-2.0 |
| Image | `ghcr.io/projectnessie/nessie:0.110.1` (not on Docker Hub; no documented `latest`) |
| Ports | 19120 API + web UI; 9000 management |
| Health / metrics | `:9000/q/health/started\|live\|ready`, `:9000/q/metrics` |
| OpenAPI | `:19120/nessie-openapi/openapi.yaml` |
| Version store | `nessie.version.store.type`: default `IN_MEMORY` (never serious use); `ROCKSDB` single node; `JDBC2`+Postgres |

## Endpoints

| Purpose | Path |
|---------|------|
| Iceberg REST base | `/iceberg` (client adds `v1`) |
| Branch via URI | `/iceberg/<branch>` |
| Warehouse (pipe mandatory) | `/iceberg/<ref>\|<warehouse>`, e.g. `/iceberg/\|pii` |
| Create ref / merge | `POST /api/v2/trees`, `POST /api/v2/trees/{branch}/history/merge` |
| OAuth token | `POST /v1/oauth/tokens` -> 501 |

## Engine One-Liners

| Engine | Setting |
|--------|---------|
| Flink 2.3 | `'catalog-impl'='org.apache.iceberg.nessie.NessieCatalog'` + `'io-impl'='org.apache.iceberg.aws.s3.S3FileIO'` + `iceberg-aws-bundle` (**`catalog-type='nessie'` throws**) |
| Trino | `iceberg.catalog.type=rest`, `iceberg.rest-catalog.uri=.../iceberg/`, `vended-credentials-enabled=true` |
| pyiceberg | `type: rest`, `uri: .../iceberg/<branch>` (not `prefix`) |
| Spark | `type=rest`, `uri=.../iceberg/main/` |

## Version Matrix (from notes)

| Component | Value |
|-----------|-------|
| Iceberg | 1.12.0; bundles Nessie client 0.108.8 |
| Spark extensions | `nessie-spark-extensions-*:0.108.8` |
| Flink (Iceberg 1.12.0 modules) | 1.20, 2.1, 2.2, 2.3; Maintained: 1.20, 2.2, 2.3; EOL: 2.0, 2.1 |
| Trino | Nessie recommends 443+ (484 is current) |
| pyiceberg | 0.12.0; needs Nessie >=0.101.1 and >=0.105.3 (0.110.1 ok) |

## Traps

| Trap | Reality |
|------|---------|
| `CREATE BRANCH` SQL in Trino/Flink | Spark-only; Trino: use Nessie CLI (or REST) |
| Full Iceberg REST spec | No scan planning advertised; REST path labelled "experimental" |
| Credential vending | OFF by default; `sts-endpoint` needed off-AWS |
| Trino + request signing | Unsupported; vending required |
| pyiceberg `s3.path-style-access` | Doesn't exist; `s3.force-virtual-addressing` |
| pyiceberg request signing | Only FsspecFileIO + s3fs |
| MVs in Trino | Unavailable on both nessie and rest types |
| Nessie Flink docs / Context7 | Stale; Context7 not independent |

## Related

- [index](index.md) | [client-configuration](patterns/client-configuration.md) | [branching-wap](patterns/branching-wap.md)
