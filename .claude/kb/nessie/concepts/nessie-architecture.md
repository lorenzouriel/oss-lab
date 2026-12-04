# Nessie Architecture

> **Purpose**: What Nessie stores, the two APIs it serves, version-store backends, refs/commits/merges, isolation model
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

Nessie (0.110.1, released 2026-11-21, Apache-2.0, still on a `0.x` line) describes itself as a "Transactional Catalog for Data Lakes with Git-like semantics". It is one Quarkus server that serves **two** APIs from the same process: the Iceberg REST API and Nessie's native REST API. For catalog *comparison* see [catalog-wars](../../lakehouse/concepts/catalog-wars.md); this file covers how Nessie itself works.

## The Concept

### Nessie stores pointers, not data

Content types: `ICEBERG_TABLE`, `DELTA_LAKE_TABLE`, `ICEBERG_VIEW`, `NAMESPACE`, `UDF` (plus `UNKNOWN`). An `IcebergTable` entry holds the **metadata file location plus snapshot/schema/spec/sort-order ids**, not data and not the metadata itself.

```text
Nessie commit  = atomic move of table pointers across many tables
Data + Iceberg metadata files = object storage (SeaweedFS) -- NOT versioned by Nessie
Reclaiming unreferenced files = nessie-gc (separate image)
```

### Native API v2 (`/api/v2/trees`)

```text
GET/POST  /api/v2/trees                         list / create reference
GET/PUT/DELETE /api/v2/trees/{ref}              get / assign / drop
GET  /api/v2/trees/{ref}/entries | history | recent-changes
GET  /api/v2/trees/{ref}/contents[/{key}]       POST .../contents
POST /api/v2/trees/{branch}/history/commit
POST /api/v2/trees/{branch}/history/merge
POST /api/v2/trees/{branch}/history/transplant  (cherry-pick)
```

API v1 (`/api/v1`) also exists and older pages still use it. Whether v1 is deprecated is **UNVERIFIABLE** (no statement found); prefer v2. OpenAPI spec: `/nessie-openapi/openapi.yaml` on the API port.

### Isolation model

Read Committed, Repeated Read and Serializable are supported, **all via optimistic locking only**; no pessimistic locking. State is tracked **per table**; on a table-level conflict Nessie rejects or delegates to the table format.

### Merge behaviours

`NORMAL`, `FORCE`, `DROP`, set globally (`BEHAVIOR`) or per content key (`BEHAVIORS key = kind`); `DRY` does a dry run (CLI / Spark SQL grammar).

### Version store (`nessie.version.store.type`)

Default is **`IN_MEMORY`**: "Do not use for any serious use case."

| Type | Status per docs |
|------|-----------------|
| `IN_MEMORY` | dev / local testing only |
| `ROCKSDB` | "production, single node only" |
| `JDBC2` | production (`JDBC` deprecated) |
| `MONGODB2` | production (`MONGODB` deprecated) |
| `BIGTABLE` | production |
| `DYNAMODB` | beta; "Not recommended for use with Nessie Catalog" (row-size limit) |
| `CASSANDRA2` | experimental, known issues (`CASSANDRA` deprecated for removal) |

```properties
# Single-node lab (opinion, flagged: docs only say ROCKSDB = production, single node)
nessie.version.store.type=ROCKSDB
nessie.version.store.persist.rocks.database-path=/path/to/persistent/volume
# default path is /tmp/nessie-rocksdb-store -- not durable

# Alternative if Postgres already exists
nessie.version.store.type=JDBC2
nessie.version.store.persist.jdbc.datasource=postgresql
quarkus.datasource.postgresql.jdbc.url=jdbc:postgresql://localhost:5432/my_database
quarkus.datasource.postgresql.username=<user>
quarkus.datasource.postgresql.password=<password>
```

The first two JDBC2 lines are assembled from property descriptions on the configuration page; the three `quarkus.datasource` lines are quoted.

### "Nessie Catalog"

The server-side component implementing the Iceberg REST catalog **and owning object-store access** (S3 request signing, session credentials). Nessie therefore needs access to your object store. See [iceberg-rest-compat](iceberg-rest-compat.md).

## Quick Reference

| Fact | Value |
|------|-------|
| Image | `ghcr.io/projectnessie/nessie:0.110.1` (mirror `quay.io`); not on Docker Hub; no documented `latest` |
| API / UI port | 19120 |
| Management port | 9000 (`/q/health/started\|live\|ready`, `/q/metrics`) |
| Run line (documented) | `docker run -p 19120:19120 -p 9000:9000 ghcr.io/projectnessie/nessie:0.110.1` |
| Other images | `nessie-cli`, `nessie-gc`, `nessie-server-admin` (same tag) |
| Java for runner jar | 17+ |
| Env-var convention | Quarkus style (uppercase, dots to underscores); spelling for user-named segments (warehouse/bucket) **not verified** -- mount `application.properties` into `/deployments/config` instead |

The web UI views branches/tags and content; whether it can create or merge refs is **not documented**.

## Common Mistakes

### Wrong

```text
Running the default image config and trusting it (IN_MEMORY: state lost on restart).
Pulling nessie from Docker Hub or assuming a :latest tag.
```

### Correct

```text
Set nessie.version.store.type=ROCKSDB (or JDBC2) with a persistent path; pin ghcr.io/projectnessie/nessie:0.110.1.
```

## Related

- [iceberg-rest-compat](iceberg-rest-compat.md)
- [branching-wap](../patterns/branching-wap.md)
- [catalog-wars (comparison)](../../lakehouse/concepts/catalog-wars.md)
- [iceberg-v3 (format spec)](../../lakehouse/concepts/iceberg-v3.md)
