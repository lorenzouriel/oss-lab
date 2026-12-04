# SeaweedFS Knowledge Base

> **Purpose**: The lab's object store: Apache Iceberg v2 warehouse and landing buckets on SeaweedFS 4.56, replacing MinIO (ADR-012)
> **MCP Validated**: 2026-12-04

**This domain supersedes [../minio/index.md](../minio/index.md) as the lab's object store.** MinIO's repository was archived with no official images; see [status-and-licensing](../minio/concepts/status-and-licensing.md) for why. SeaweedFS is Apache-2.0 and actively released (4.56, 2026-11-30).

**Headline:** `If-None-Match: *` is honoured, enforced atomically under an exclusive per-path lock, and returns 412 on conflict, so SeaweedFS is safe as an Iceberg warehouse. This is source-traced at tag 4.56, not yet empirically run: see [s3-compatibility](concepts/s3-compatibility.md).

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [architecture](concepts/architecture.md) | Master/volume/filer/S3 components, filer store, ports, image, release, licence |
| [s3-compatibility](concepts/s3-compatibility.md) | Conditional writes chain, versioning, object lock, path-style, region, multipart ETags |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [deployment-and-identity](patterns/deployment-and-identity.md) | `weed server` command, `s3.json` identities, bucket bootstrap, lab-blocking gotchas |
| [engine-s3-config](patterns/engine-s3-config.md) | Trino, Flink/Iceberg, pyiceberg, DuckDB, Nessie S3 settings; Nessie secret URN wiring |

---

## Quick Reference

See [quick-reference](quick-reference.md).

Related: [catalog-configuration](../trino/patterns/catalog-configuration.md), [client-configuration](../nessie/patterns/client-configuration.md), [iceberg-v3](../lakehouse/concepts/iceberg-v3.md).

## Agent Usage

No SeaweedFS specialist agent exists.

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| `@data-platform-engineer` | engine-s3-config, s3-compatibility | Engine S3 settings, conditional-write verification |
| `@lakehouse-architect` | architecture, s3-compatibility | Storage decisions, built-in vs Nessie catalog |
| `@shell-script-specialist` | deployment-and-identity | `weed server` launch, bucket bootstrap, smoke tests |
