# MinIO Knowledge Base

> **Purpose**: The truth about MinIO for someone deciding whether to use it, or maintaining something that already does
> **MCP Validated**: 2026-12-03

## Status Warning (read first)

**The `minio/minio` repository was archived on 2026-04-25 ("THIS REPOSITORY IS NO LONGER MAINTAINED"). Official container images and binaries are gone (Docker Hub 404, quay.io 401, `dl.min.io` 410).** This lab has switched to SeaweedFS: see [seaweedfs](../seaweedfs/index.md).

Two separate findings, never to be blurred:
- **Licence: clean.** AGPL-3.0, OSI-approved, never relicensed. Licence audit: PASS.
- **Maintenance and supply chain: broken.** Archived, source-only, no pullable image, community docs redirected into proprietary AIStor docs. Supply-chain audit: FAIL.

This domain is decision support plus operational reference, not a recommendation.

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [status-and-licensing](concepts/status-and-licensing.md) | Licence vs maintenance, supply chain, Console nuance, alternatives |
| [s3-compatibility](concepts/s3-compatibility.md) | Conditional writes, path-style, region, multipart, versioning, SNSD |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [bucket-and-identity-setup](patterns/bucket-and-identity-setup.md) | Build from source, `mc` bootstrap, users, health, ops |
| [engine-s3-config](patterns/engine-s3-config.md) | Trino, Flink/Iceberg, PyIceberg, DuckDB, Nessie S3 settings |

---

## Quick Reference

See [quick-reference](quick-reference.md).

Related: [iceberg-v3](../lakehouse/concepts/iceberg-v3.md), [catalog-configuration](../trino/patterns/catalog-configuration.md), [client-configuration](../nessie/patterns/client-configuration.md).

## Agent Usage

No MinIO specialist agent exists.

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| `@data-platform-engineer` | engine-s3-config, s3-compatibility | Engine S3 settings, conditional-write checks |
| `@lakehouse-architect` | status-and-licensing, s3-compatibility | Storage decisions, replacement assessment |
| `@shell-script-specialist` | bucket-and-identity-setup | `mc` bootstrap scripts (`mc anonymous`, not `mc policy`) |
