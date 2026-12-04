# Nessie Knowledge Base

> **Purpose**: Operating Project Nessie 0.110.1 -- Iceberg REST endpoint, per-engine client config, branch/WAP mechanics, version floors
> **MCP Validated**: 2026-12-03

Scope: this domain owns **operations**. The catalog **comparison** lives in [lakehouse catalog-wars](../lakehouse/concepts/catalog-wars.md); the format spec in [iceberg-v3](../lakehouse/concepts/iceberg-v3.md). No re-ranking here.

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [nessie-architecture](concepts/nessie-architecture.md) | Pointers-not-data model, native API v2, version stores, ops/ports/images |
| [iceberg-rest-compat](concepts/iceberg-rest-compat.md) | `/iceberg` base path, branch/warehouse selection, endpoints, vending vs signing |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [client-configuration](patterns/client-configuration.md) | Flink 2.3, Trino, pyiceberg, Spark config; pyiceberg caveats; stale docs |
| [branching-wap](patterns/branching-wap.md) | Engine scope of branch SQL (Spark-only), REST-driven WAP, unverified items |

---

## Quick Reference

See [quick-reference.md](quick-reference.md).

## Key Warnings

- Branch SQL (`CREATE/MERGE BRANCH`) is **Spark-only**; the two `lakehouse/` files present it unqualified (see branching-wap).
- Flink cannot use `catalog-type='nessie'`; use `catalog-impl`.
- Nessie 0.110.1 research is source-verified; items marked UNVERIFIABLE are not safe to design on.

## Agent Usage

No Nessie specialist agent exists; these agents are the closest fit.

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| `@lakehouse-architect` | concepts/iceberg-rest-compat.md, patterns/branching-wap.md | Catalog topology, WAP design |
| `@data-platform-engineer` | patterns/client-configuration.md, concepts/nessie-architecture.md | Deploying Nessie, Trino/pyiceberg config |
| `@streaming-engineer` | patterns/client-configuration.md (Flink section) | Flink 2.3 writes via NessieCatalog |
