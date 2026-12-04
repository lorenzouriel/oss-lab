# Bucket and Identity Setup

> **Purpose**: Building and running archived MinIO, `mc` bootstrap (alias, buckets, anonymous access, versioning, ILM, users, policies), health and ops
> **Confidence**: 0.88
> **MCP Validated**: 2026-12-03

## Overview

For maintainers of an existing MinIO deployment. The image no longer exists on Docker Hub or Quay, so it must be built from the archived source (see [status-and-licensing](../concepts/status-and-licensing.md)). `mc` syntax comes from MinIO's CLI reference (now served under `docs.min.io/aistor/`, same `mc` binary) with `minio/mc` source as a second witness. The compose and bootstrap below were assembled from verified parts and **not executed**. This lab's actual store is SeaweedFS: [seaweedfs](../../seaweedfs/index.md).

## The Pattern

```bash
# ============================================================
# Build the image (only route; no pullable image exists)
# ============================================================
git clone https://github.com/minio/minio
cd minio && git checkout RELEASE.2025-10-15T17-29-55Z
TAG=local/minio:RELEASE.2025-10-15T17-29-55Z make docker
# Dockerfile.release downloads from dl.min.io (410 Gone); only the
# plain root Dockerfile (copies a locally built binary) works.
# Root Dockerfile is FROM scratch: no /bin/sh in an mc image built from it.
```

```yaml
# ============================================================
# compose: server (shape from MinIO's own example; tag NOT copied)
# ============================================================
services:
  minio:
    image: local/minio:RELEASE.2025-10-15T17-29-55Z
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: minioadmin
      MINIO_ROOT_PASSWORD: minioadmin-change-me
      MINIO_API_STALE_UPLOADS_EXPIRY: "1h"
      # MINIO_DOMAIN deliberately UNSET -> path-style only
    ports:
      - "127.0.0.1:9000:9000"   # S3 API
      - "127.0.0.1:9001:9001"   # Console (deprecated upstream)
    volumes:
      - minio-data:/data        # MUST be empty on first start
    healthcheck:
      test: ["CMD", "mc", "ready", "local"]   # MinIO's own compose form
      interval: 5s
      timeout: 5s
      retries: 5
volumes:
  minio-data:
```

```bash
# ============================================================
# mc bootstrap (one-shot init; mc must be built locally too)
# ============================================================
mc alias set lab http://127.0.0.1:9000 minioadmin minioadmin-change-me
mc mb --ignore-existing lab/warehouse        # -p is short for --ignore-existing
mc mb --ignore-existing lab/landing

# Anonymous access: mc anonymous, NOT mc policy. Permission FIRST, then target.
mc anonymous set download lab/landing
mc anonymous set none     lab/warehouse      # none == private
mc anonymous get          lab/warehouse

# Optional: versioning + noncurrent expiry (not required by Iceberg)
mc version enable lab/warehouse
mc ilm rule add --noncurrent-expire-days 7 lab/warehouse   # 'mc ilm add' is hidden-but-live

# Identity for an engine (secret >= 8 chars, not retrievable later)
mc admin user add lab iceberg iceberg-secret-change-me
mc admin policy attach lab readwrite --user iceberg
mc admin info lab
```

```bash
# ============================================================
# Health and ports
# ============================================================
curl -f http://127.0.0.1:9000/minio/health/live    # 200 (429 = route elsewhere)
curl -f http://127.0.0.1:9000/minio/health/ready   # 200, 429, 503
# /cluster and /cluster/read exist (write/read quorum); docs say nothing
# about single-node semantics. Empirically 200 on the lab's SNSD instance.
```

## Facts to Keep

- **`mc policy` is a silent no-op that exits 0**: `Hidden: true`, prints "Please use 'mc anonymous'", returns nil `[P-CODE]`. A script calling `mc policy set` does nothing and reports success.
- **Deprecated admin forms** (hidden stubs): `policy set`->`attach`, `unset`->`detach`, `add`->`create`, `update`->`attach` `[P-CODE]`. Deprecation release tags are unverified.
- **`mc admin` is not restricted** for lab commands: `cmd/admin-router.go` at archived master still registers `/info`, `/add-user`, `/add-canned-policy`, policy attach/detach `[P-CODE]`. Only the Console's LDAP/OIDC login went.
- **Abort-incomplete-multipart lifecycle**: no `mc ilm rule add` flag exists (zero source matches). Only `mc ilm rule import`, which **overwrites all rules** (export first). The JSON shape lives in `minio-go` and was **not verified; confirm it before use**. Server-side cleanup already runs by default.
- **Console port is random** unless `--console-address` is set (README; flag has no default value), so `":9001"` is required for a stable port. `--address` defaults to `:9000`.
- Credentials: `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD`, defaulting to `minioadmin:minioadmin`. The older `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` were still wired up in the final release but appear on no current MinIO page; the deprecating release is unverified.
- `mc alias set`: alias must start with a letter; re-running overwrites; `MC_HOST_<ALIAS>` gives a temporary alias.
- Never grant anonymous access on the warehouse bucket (`download`/`public` are whole-bucket grants).
- `mc` image tags (`minio/mc:${release}`, `latest`, `-cpuv1`) were real but are unserved.

## Quick Reference

| Task | Command |
|------|---------|
| Alias | `mc alias set ALIAS URL KEY SECRET` |
| Bucket | `mc mb --ignore-existing ALIAS/BUCKET` |
| Anonymous | `mc anonymous set none\|download\|upload\|public ALIAS/BUCKET` |
| User | `mc admin user add ALIAS KEY SECRET` |
| Attach policy | `mc admin policy attach ALIAS POLICY --user USER` |
| Lifecycle | `mc ilm rule add\|ls\|export\|import` |

## Common Mistakes

### Wrong

```bash
mc policy set download lab/landing     # no-op, exits 0
mc admin policy set lab readwrite ...  # deprecated stub
image: minio/minio:RELEASE.2025-10-15T17-29-55Z   # does not pull
```

### Correct

```bash
mc anonymous set download lab/landing
mc admin policy attach lab readwrite --user iceberg
image: local/minio:RELEASE.2025-10-15T17-29-55Z   # built locally
```

## Related

- [s3-compatibility](../concepts/s3-compatibility.md)
- [engine-s3-config](engine-s3-config.md)
- [status-and-licensing](../concepts/status-and-licensing.md)
