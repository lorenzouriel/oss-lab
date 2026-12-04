# SeaweedFS Architecture

> **Purpose**: Components, data path, filer metadata stores, ports, image and release facts, licence
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-04

## Overview

SeaweedFS is **not** a MinIO-style flat erasure-coded object store. It is a Haystack-style blob store with a separate metadata layer, and the S3 API is a *gateway* translating S3 onto that metadata layer. Release **4.56** (2026-11-30) was read; cadence is roughly weekly, so **pin the tag**. Licence: **Apache-2.0**, confirmed from the LICENSE file at tag 4.56.

## The Four Components

| Component | Port | Role |
|-----------|------|------|
| master | 9333 | Topology, volume assignment, Raft leader. Knows volumes, **not** object names |
| volume server | 8080 | Blob storage: needles in large append-only volume files, addressed by opaque file IDs |
| filer | 8888 | Namespace: path to entry (attributes, chunk list of fids). Needs a metadata store. Buckets and keys live here |
| S3 gateway | 8333 | S3 REST translated to filer gRPC; buckets are directories, objects are filer entries |

Ports confirmed from `weed/command/server.go@4.56`. The "gRPC = HTTP + 10000" convention is **unverified** (the `-*.port.grpc` flags default to 0; fallback not traced). Other defaults seen: iam 8111, webdav 7333, sftp 2022, debug 6060.

## Data Path for an S3 PUT

1. Client to S3 gateway (8333); SigV4 verified against the identities config.
2. Gateway asks the master for a volume assignment, streams the body to the volume server, gets fids (chunks).
3. Gateway calls filer `CreateEntry` at `/buckets/<bucket>/<key>` with the chunk list, ETag and the optional `WriteCondition`.
4. The filer routes a conditional create to the ring-owner filer, takes an exclusive per-path lock, evaluates the condition, writes the entry to its metadata store.

Consequences:
- **Names and chunk lists live in the filer store; blobs live in volume files.** Lose the filer store and you have unreachable needles. Back up filer metadata (`fs.meta.save` / `fs.meta.load`), not only the volume directory.
- The gateway needs **both** filer and master. `weed server -s3` force-enables the filer (`server.go:290-291`).

## Filer Metadata Store

~24 backends exist at 4.56 (leveldb/leveldb2/leveldb3, rocksdb, sqlite, postgres, mysql, redis, etcd, foundationdb, and others). **Default is embedded leveldb2** (`docker/filer.toml` ships `[leveldb2] dir = "/data/filerldb2"`; `-defaultStoreDir` defaults to `"."`). For this single-node ~15 GB lab, leveldb2 is correct; larger stores are for scale or multi-filer HA. Keeping one filer also keeps the commit-safety story simplest.

`-filer.digest` (md5 vs sha256 behind ETags) must be chosen when the store is created and never changed; the source help text says switching means copying metadata into a new store.

## Image and Container Facts

- Images: **`chrislusf/seaweedfs`** (Docker Hub) and **`ghcr.io/chrislusf/seaweedfs`**; both verified serving 4.56. **`ghcr.io/seaweedfs/seaweedfs` does not exist** (401).
- The default variant fits the lab; `_large_disk` is for volumes beyond 30 GB.
- Container runs as root first, `chown -R seaweed:seaweed /data` if ownership mismatches, then drops privileges (first boot may pause).
- **FIPS 140-3 mode is on by default** in the container (`WEED_FIPS_MODE_DEFAULT=on`); escape hatch `-e WEED_FIPS_MODE=off`. Not expected to affect plain-HTTP SigV4.
- `docker run seaweedfs` with no args starts `weed mini`. How `mini` differs from `weed server -s3` is **unverified** (`mini.go` not read).

## Built-in Extras

SeaweedFS ships its **own Iceberg REST Catalog** (`-s3.port.iceberg`, default 8181, `0` disables) and a Lance server (9101). Readers who do not need branching may use the built-in catalog; this lab uses Nessie and disables both.

## Quick Reference

| Fact | Value |
|------|-------|
| Release / licence | 4.56 / Apache-2.0 |
| Health endpoints | `/healthz`, `/readyz`, `/status` (S3 8333 serves all three) |
| Default filer store | embedded leveldb2 |
| Default data dir | `os.TempDir()` (trap) |

## Common Mistakes

### Wrong

```text
Back up only /data/volumes; treat the filer store as disposable.
Pull ghcr.io/seaweedfs/seaweedfs:latest.
```

### Correct

```text
Back up the filer store too. Pull chrislusf/seaweedfs:4.56 (or ghcr.io/chrislusf/seaweedfs:4.56).
```

## Related

- [s3-compatibility](s3-compatibility.md)
- [deployment-and-identity](../patterns/deployment-and-identity.md)
- [status-and-licensing](../../minio/concepts/status-and-licensing.md)
