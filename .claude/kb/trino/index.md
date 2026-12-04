# Trino Knowledge Base

> **Purpose**: Trino 484 as the SQL engine over an Iceberg lakehouse - catalog configuration, Iceberg DML and maintenance, federation, memory, dbt-trino
> **MCP Validated**: 2026-12-03

Source basis: trino.io/docs/current (Trino 484), dbt-trino 1.12.0 source, Trino test suite. Trino has no storage layer; durability, file layout and snapshot retention are Iceberg / catalog / object-store concerns.

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [concepts/architecture.md](concepts/architecture.md) | Coordinator/worker, execution ladder, why a query is slow, Java 25 |
| [concepts/iceberg-connector.md](concepts/iceberg-connector.md) | Catalog types, format versions, S3 filesystem, capability limits |
| [concepts/federation.md](concepts/federation.md) | Postgres / SQL Server / MongoDB pushdown and its limits |
| [concepts/memory-and-spill.md](concepts/memory-and-spill.md) | Memory properties, invariants, legacy spill, OOM diagnosis |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [patterns/catalog-configuration.md](patterns/catalog-configuration.md) | Iceberg (REST/Nessie) + S3, Postgres, SQL Server, Mongo catalog files |
| [patterns/iceberg-dml.md](patterns/iceberg-dml.md) | CREATE with partitioning, MERGE, time travel, metadata tables, CDF |
| [patterns/table-maintenance.md](patterns/table-maintenance.md) | optimize, expire_snapshots, remove_orphan_files, min-retention |
| [patterns/dbt-trino.md](patterns/dbt-trino.md) | profiles.yml, incremental strategies, properties quoting, Nessie limits |

---

## Quick Reference

- [quick-reference.md](quick-reference.md) - Fast lookup tables and top gotchas

## Related Domains

- [lakehouse](../lakehouse/index.md) - Iceberg format spec and catalog comparison (owned there, not here)
- [nessie](../nessie/index.md) - Nessie operations
- [seaweedfs](../seaweedfs/index.md) - S3-compatible object store

## Agent Usage

No Trino specialist agent exists; these agents are the closest fit.

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| lakehouse-architect | concepts/iceberg-connector.md, concepts/federation.md | Catalog type, format version, federation vs landing data |
| data-platform-engineer | patterns/catalog-configuration.md, patterns/table-maintenance.md, concepts/memory-and-spill.md | Deploy, S3 config, maintenance jobs, sizing |
| dbt-specialist | patterns/dbt-trino.md | Silver-to-Gold models, incremental strategies |
| sql-optimizer | concepts/architecture.md, concepts/federation.md, patterns/iceberg-dml.md | Slow queries, pushdown, EXPLAIN, small files |
