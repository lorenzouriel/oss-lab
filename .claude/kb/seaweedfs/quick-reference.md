# SeaweedFS Quick Reference

> **Purpose**: Fast lookup of ports, flags, gotchas and engine settings
> **MCP Validated**: 2026-12-04

## Facts

| Item | Value |
|------|-------|
| Release | 4.56 (2026-11-30), weekly cadence: pin the tag |
| Licence | Apache-2.0 (LICENSE file) |
| Image | `chrislusf/seaweedfs`, `ghcr.io/chrislusf/seaweedfs` (**not** `ghcr.io/seaweedfs/...`) |
| Ports | 9333 master, 8080 volume, 8888 filer, 8333 S3 |
| Built-in extras | Iceberg REST 8181, Lance 9101 (set both to `0`) |
| Healthcheck | `GET http://127.0.0.1:8333/healthz` |
| Default filer store | embedded leveldb2 |
| Addressing / region | path-style default; region never validated |

## Conditional Writes

`If-None-Match: *` on PutObject: honoured, **atomic** (exclusive per-path lock in the filer), **412 `PreconditionFailed`** on conflict. Also on CompleteMultipartUpload and CopyObject. Source-traced at 4.56, **not empirically run**: run the two-PUT test ([s3-compatibility](concepts/s3-compatibility.md)).

## Lab-Blocking Gotchas

| Gotcha | Fix |
|--------|-----|
| `-dir` defaults to `os.TempDir()` | Set `-dir=/data` on a volume (incl. filer leveldb dir) |
| No `-s3.config` = no authentication | Always pass it; smoke-test unsigned request after boot |
| Filer store holds names and chunk lists | Back up filer metadata, not only volumes |
| Port 8181 taken by built-in Iceberg catalog | `-s3.port.iceberg=0 -s3.port.lance=0` |
| `-autoCreateBucket` is admin-only | Create buckets explicitly |

## Engine Settings (endpoint `http://seaweedfs:8333`)

| Engine | Key settings |
|--------|--------------|
| Trino 484 | `fs.s3.enabled=true`, `s3.endpoint`, `s3.path-style-access=true` |
| Flink 2.3 | `io-impl=S3FileIO`, `s3.path-style-access=true`, plus `iceberg-aws-bundle-1.12.0.jar` |
| pyiceberg | `s3.endpoint` alone; never `s3.path-style-access` |
| DuckDB | `ENDPOINT 'host:8333'` (no scheme), `URL_STYLE 'path'`, `USE_SSL false` |
| Nessie 0.110.1 | `...s3.default-options.*`; `access-key` is a secret URN (see engine-s3-config) |

## Commands

```bash
aws --endpoint-url http://127.0.0.1:8333 s3 mb s3://lakehouse
echo "s3.bucket.create -name lakehouse" | docker exec -i seaweedfs weed shell -master=localhost:9333
```

## Corrections to Common Claims

- "No object lock / no versioning" is **false**: both supported at 4.56 (leave versioning off for Iceberg).
- gRPC = HTTP + 10000 is **unverified**.

See [engine-s3-config](patterns/engine-s3-config.md) and [deployment-and-identity](patterns/deployment-and-identity.md).
