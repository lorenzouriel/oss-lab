# MinIO Quick Reference

> **Purpose**: Fast lookup of status, S3 behaviour, `mc` commands and engine settings
> **MCP Validated**: 2026-12-03

## Status

| Question | Answer | Tier |
|----------|--------|------|
| Licence | AGPL-3.0 (OSI-approved), never relicensed | `[P-CODE]` |
| Maintained? | No: archived 2026-04-25 | `[P-CODE]` |
| Last release | `RELEASE.2025-10-15T17-29-55Z` | `[P-REL]` |
| Docker Hub / quay.io / dl.min.io | 404 / 401 / 410 | `[P-EMP]` |
| Community docs | 301 into proprietary `docs.min.io/aistor/` | `[P-EMP]` |
| Successor | AIStor, not AGPL | `[P-CODE]` |
| Console | Deprecated and moved, still vendored; LDAP/OIDC login removed | `[P-REL]`/`[P-CODE]` |

## S3 Behaviour (source-read, not run live)

| Topic | Fact |
|-------|------|
| `If-None-Match: *` | 412 if key exists; PutObject, CreateMultipartUpload, CompleteMultipartUpload |
| Delete-marker current version | Counts as absent |
| Acceptance test | Two PUTs with `If-None-Match: *`: expect 200 then 412 |
| Addressing | Path-style only unless `MINIO_DOMAIN` + wildcard DNS |
| Region | Client requirement; `us-east-1` is convention, not a MinIO default |
| Stale multipart | Cleaned server-side, 24h default |
| SNSD | Versioning and object lock work (`[P-ARCH]`); `/data` must be empty on first start |

## Operations

| Item | Value |
|------|-------|
| Run | `minio server /data --console-address ":9001"` |
| Ports | 9000 (S3), 9001 (Console; random if flag omitted) |
| Credentials | `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` (default `minioadmin`) |
| Health | `/minio/health/live`, `/minio/health/ready` |
| Build | `TAG=local/minio:<release> make docker` (root `Dockerfile`) |

## `mc` Commands

| Task | Command |
|------|---------|
| Alias | `mc alias set lab http://127.0.0.1:9000 KEY SECRET` |
| Bucket | `mc mb --ignore-existing lab/warehouse` |
| Anonymous | `mc anonymous set none lab/warehouse` |
| User | `mc admin user add lab iceberg SECRET` |
| Policy | `mc admin policy attach lab readwrite --user iceberg` |

`mc policy` silently does nothing and exits 0. `mc ilm rule add` has no abort-incomplete-multipart flag; `mc ilm rule import` overwrites all rules.

## Engine Settings

| Engine | Key settings |
|--------|--------------|
| Trino | `fs.s3.enabled=true` (defaults false; was `fs.native-s3.enabled`), `s3.endpoint`, `s3.path-style-access=true` |
| Flink/Iceberg | `io-impl=...S3FileIO`, `iceberg-aws-bundle`, Flink 2.3 + runtime 1.12.0, `config.yaml` |
| PyIceberg | `s3.endpoint` only; no `s3.path-style-access` |
| DuckDB | `CREATE SECRET (TYPE s3, URL_STYLE 'path', USE_SSL false)`; `SET s3_*` is legacy, not deprecated |

## Related

- [index](index.md)
- [status-and-licensing](concepts/status-and-licensing.md)
- [engine-s3-config](patterns/engine-s3-config.md)
