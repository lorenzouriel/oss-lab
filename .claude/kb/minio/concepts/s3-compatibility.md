# MinIO S3 Compatibility

> **Purpose**: Source-verified S3 behaviour of the archived community server: conditional writes, addressing, region, multipart, versioning, object lock, SNSD
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

No MinIO-authored community S3 compatibility matrix exists any more (community docs 301 into proprietary AIStor docs), so feature claims here are anchored to the **archived source tree** `[P-CODE]`, not to AIStor pages. Everything below was **read from source, not run live** unless marked otherwise. Trino states from the client side: *"only AWS S3 and MinIO are tested for compatibility"* `[P-DOC]`. See [status-and-licensing](status-and-licensing.md) for why that tested status no longer implies a maintained dependency.

## Conditional Writes: supported (source-verified)

`If-None-Match: *` is honoured. Iceberg and pyiceberg commits rely on this atomic create-if-absent.

- `checkPreconditionsPUT` (`cmd/object-handlers-common.go`) returns 412 `ErrPreconditionFailed` when `If-None-Match` matches `[P-CODE]`.
- `isETagEqual` returns `true` when the header is `*`, so `*` matches any existing object `[P-CODE]`.
- Wired into three handlers: **PutObject, CreateMultipartUpload, CompleteMultipartUpload** `[P-CODE]`.
- `If-Match` is also implemented with the same 412.

Caveats:
1. A key whose **current version is a delete marker counts as absent**, so `If-None-Match: *` succeeds. Correct S3 behaviour, surprising if you expected the tombstone to block.
2. **Source-read, not a live run.** Run a two-competing-PUT acceptance test: same key with `If-None-Match: *` twice, expect 200 then 412.

**Do not be misled by issue #20346** ("not compatible with new S3 conditional write feature"). It was closed "working as intended" 2024-08-29: a **client** bug, old `minio-go` sent a quoted `"*"`; fixed in minio-go **v7.0.72** `[P-REL/issue]`. MinIO's own blog is marketing colour only; it names no release.

## Addressing Style: path-style is mandatory here

Verbatim from MinIO's settings reference: *"Omitting this setting directs MinIO AIStor to only accept the default path-style requests."* (`MINIO_DOMAIN`) `[P-DOC]`; the OSS config README corroborates `[P-CODE]`. Virtual-host style also needs wildcard DNS (and a wildcard cert under TLS). In a lab reached at `http://minio:9000` with `MINIO_DOMAIN` unset, **every client must use path-style**; otherwise a client resolves `warehouse.minio:9000`, fails DNS, and the error looks like a credential or network fault. Garage documents both styles, so this is not universal.

## Region: a client requirement, not MinIO's

- Server setting is `MINIO_SITE_REGION` (*"name of the location of the server"*); the README states **no default** `[P-CODE]`.
- **No MinIO source states `us-east-1` is its default. Do not claim it.**
- `us-east-1` is `mc mb --region`'s default (client) and DuckDB's S3 secret default `[P-CODE]`/`[P-DOC]`: a defensible **convention**, nothing more.
- Trino `s3.region` is not required (no `@NotNull`, applied `ifPresent`); Iceberg `client.region` applied only when non-null; PyIceberg auto-resolves region for AWS only, so set it for MinIO.

## Multipart

Full family registered in `cmd/object-multipart-handlers.go`: create, put part, copy part, list parts, list uploads, abort, complete `[P-CODE]`. Stale uploads are cleaned server-side by default (`internal/config/api/api.go`): `stale_uploads_expiry=24h` (`MINIO_API_STALE_UPLOADS_EXPIRY`), `stale_uploads_cleanup_interval=6h` `[P-CODE]`. No lifecycle rule is needed. There is no `mc ilm rule add` flag for abort-incomplete-multipart (zero source matches); see [bucket-and-identity-setup](../patterns/bucket-and-identity-setup.md).

## Versioning, Object Lock, SNSD

Single-node single-drive (SNSD) implements a zero-parity erasure backend supporting **Versioning** and **Object Locking / Retention**. These come from **April-2025 Wayback snapshots** of MinIO pages `[P-ARCH]`; no live MinIO URL documents SNSD any more.

- Versioning on a bucket with data creates a `NULL` version ID for every existing object `[P-DOC]`.
- Object lock is set at bucket creation only (`mc mb --with-lock`) `[P-DOC]`/`[P-CODE]`.
- Lakehouse caution (research reasoning): object lock blocks Iceberg's snapshot-expiry and orphan-file deletes; keep it off warehouse buckets. Versioning is not required by Iceberg; pair with a noncurrent-expiry rule if enabled.
- **`/data` must be empty on first start**: a volume with existing files and no backend data makes MinIO error and refuse to boot `[P-ARCH]`.
- No NFS or network storage: the consistency model requires local drives `[P-ARCH]`.
- The archived overview sentence "SNSD deployment provides failover protections" is almost certainly a docs typo (the SNSD page says zero-parity provides no added reliability). Do not quote it.

## Quick Reference

| Feature | Status | Tier |
|---------|--------|------|
| `If-None-Match: *` | 412 on existing key | `[P-CODE]` |
| Delete-marker current version | Counts as absent | `[P-CODE]` |
| Path-style | Only mode unless `MINIO_DOMAIN` set | `[P-DOC]` |
| `us-east-1` as MinIO default | Not stated anywhere | unverified |
| Versioning / object lock on SNSD | Supported | `[P-ARCH]` |
| Stale multipart cleanup | 24h default | `[P-CODE]` |

## Common Mistakes

### Wrong

```text
"MinIO lacks conditional writes (see issue #20346)"   # client bug, fixed in minio-go v7.0.72
"us-east-1 is MinIO's default region"                 # no source says so
virtual-host client config against http://minio:9000  # DNS failure
```

### Correct

```text
Verify with: PUT key with If-None-Match: * twice -> 200 then 412
Set path-style explicitly; set region as a client-side convention
```

## Related

- [status-and-licensing](status-and-licensing.md)
- [engine-s3-config](../patterns/engine-s3-config.md)
- [iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
