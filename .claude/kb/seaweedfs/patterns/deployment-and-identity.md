# SeaweedFS Deployment and Identity

> **Purpose**: Single-node `weed server` command, healthcheck, s3.json identities, bucket bootstrap, lab-blocking gotchas
> **Confidence**: 0.85
> **MCP Validated**: 2026-12-04

## Overview

Single node, no TLS, ports on 127.0.0.1. Flags and defaults were read from source at tag 4.56. Credentials come from a JSON file passed with `-s3.config` (not MinIO-style env vars). The command line below is **assembled from source-read defaults and was not executed**, and whether `weed mini` is a better entry point is unverified.

## The Pattern

```bash
# ============================================================
# weed server: master + volume + filer + S3 in one process
# ============================================================
# Flag notes (kept out of the command: a comment after a trailing backslash breaks it)
#   -dir              MANDATORY, default is os.TempDir()
#   -volume.max=0     free disk / volume size (default 10)
#   -s3               auto-enables the filer anyway
#   -s3.config        no config = NO AUTH
#   -s3.port.iceberg  built-in Iceberg catalog, default 8181
#   -s3.port.lance    Lance server, default 9101
weed server \
  -dir=/data \
  -volume.max=0 \
  -master.volumeSizeLimitMB=1024 \
  -ip=seaweedfs -ip.bind=0.0.0.0 \
  -filer -s3 \
  -s3.port=8333 \
  -s3.config=/etc/seaweedfs/s3.json \
  -s3.port.iceberg=0 \
  -s3.port.lance=0 \
  -metricsPort=9324
# Mount a named volume or bind mount at /data. The filer leveldb2 dir
# (/data/filerldb2 in the official docker/filer.toml) must be under it.
```

```bash
# ============================================================
# Healthcheck: served by the S3 gateway itself
# ============================================================
curl -fsS http://127.0.0.1:8333/healthz
```

```json
// ============================================================
// s3.json, example 1: least privilege (identity per engine set)
// ============================================================
{
  "identities": [
    {
      "name": "lakehouse",
      "credentials": [
        { "accessKey": "lakehouse", "secretKey": "lakehouse-secret-change-me", "status": "Active" }
      ],
      "actions": [
        "Read:lakehouse", "Write:lakehouse", "List:lakehouse", "Tagging:lakehouse",
        "Read:landing", "Write:landing", "List:landing", "Tagging:landing"
      ]
    },
    {
      "name": "admin",
      "credentials": [
        { "accessKey": "seaweedadmin", "secretKey": "seaweedadmin-secret-change-me", "status": "Active" }
      ],
      "actions": ["Admin", "Read", "Write", "List", "Tagging"]
    }
  ]
}
```

```json
// ============================================================
// s3.json, example 2: minimal single admin (bootstrap / throwaway)
// ============================================================
{
  "identities": [
    {
      "name": "admin",
      "credentials": [ { "accessKey": "admin", "secretKey": "admin-secret", "status": "Active" } ],
      "actions": ["Admin", "Read", "Write", "List", "Tagging"]
    }
  ]
}
```

(The `//` comments are for the reader; strip them, the file is plain JSON.)

```bash
# ============================================================
# Bucket bootstrap (create explicitly) and open-endpoint smoke test
# ============================================================
export AWS_ACCESS_KEY_ID=seaweedadmin AWS_SECRET_ACCESS_KEY=seaweedadmin-secret-change-me
export AWS_DEFAULT_REGION=us-east-1
aws --endpoint-url http://127.0.0.1:8333 s3 mb s3://lakehouse
aws --endpoint-url http://127.0.0.1:8333 s3 mb s3://landing
# Alternative, confirmed two ways:
echo "s3.bucket.create -name lakehouse" | docker exec -i seaweedfs weed shell -master=localhost:9333
# Smoke test: an UNSIGNED request must be refused
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8333/lakehouse/   # expect 403, not 200
```

The `aws s3 mb` route is inferred from bucket PUT/DELETE routes, not executed. The expected `403` is likewise inferred (anonymous is refused once an identity is loaded; the exact code was not observed).

## Identity Rules

- Action grammar: `Action` (global) or `Action:bucket` / `Action:bucket/prefix` / `Action:bucket/prefix/*`; `*` and `?` wildcards allowed. Vocabulary includes `Read`, `Write`, `List`, `Tagging`, `Admin`, `DeleteBucket`, `BypassGovernanceRetention`, `PutBucketVersioning`.
- `List` is a separate action from `Read`. `status` must be `"Active"`. Field names are lowerCamelCase (`accessKey`, `secretKey`).
- Do **not** define an identity named `anonymous` (it grants unauthenticated callers its listed actions).
- Static-file identities are read-only via the API; changes need a config edit and reload.

## Lab-Blocking Gotchas

1. **`-dir` defaults to `os.TempDir()`** (`server.go:71`). Omitted, 15 GB of Iceberg data lands in `/tmp`. Set it **and** back it with a volume, including the filer's leveldb directory.
2. **No `-s3.config` means NO AUTHENTICATION.** "No credentials = allow all" is deliberate (so `docker run seaweedfs` works); auth engages only once at least one identity loads. A **bad config path can silently yield an open endpoint**: smoke-test after boot.
3. **Back up filer metadata, not just volume data.**
4. **Port 8181 is taken by default** by the built-in Iceberg REST catalog (and 9101 by Lance). Set both to `0`.
5. **`-autoCreateBucket` is true but admin-only**; a least-privilege identity will not auto-create its bucket.

## Quick Reference

| Need | Setting |
|------|---------|
| Persist data | `-dir=/data` on a volume |
| Turn auth on | `-s3.config=<file>` with at least 1 identity |
| Free port 8181 | `-s3.port.iceberg=0` |
| Virtual-host style | `-s3.domainName` (leave unset) |
| Healthcheck | `GET :8333/healthz` |

## Related

- [architecture](../concepts/architecture.md)
- [engine-s3-config](engine-s3-config.md)
- [s3-compatibility](../concepts/s3-compatibility.md)
