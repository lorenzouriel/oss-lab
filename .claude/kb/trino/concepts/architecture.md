# Trino Architecture

> **Purpose**: Coordinator/worker model, query execution ladder, connector/catalog model, diagnosing slow queries, runtime requirements
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

Trino is a distributed SQL query engine, not a database: "Trino is not a general-purpose relational database. It is not a replacement for databases like MySQL, PostgreSQL or Oracle. Trino was not designed to handle Online Transaction Processing (OLTP)." It has no storage layer. For Iceberg tables, durability, file layout, metadata and ACID live in Iceberg, the catalog ([nessie](../../nessie/index.md)) and object storage ([seaweedfs](../../seaweedfs/index.md)). Data loss and retention are those layers' concerns; query latency and memory are Trino's.

## Coordinator and Worker

- **Coordinator**: parses statements, plans queries, manages workers, hosts the discovery service. It builds a logical model of stages that is translated into tasks on workers.
- **Worker**: executes tasks and processes data; fetches data from connectors and exchanges intermediate data with other workers.
- Each node is one JVM; parallelism is via threads.
- "For development or testing purposes, a single instance of Trino can be configured to perform both roles." This is the single-node lab setup.

```properties
# ============================================================
# etc/config.properties - single node, coordinator AND worker
# ============================================================
coordinator=true
node-scheduler.include-coordinator=true
http-server.http.port=8080
discovery.uri=http://localhost:8080
```

Docs caveat: on larger clusters, work on the coordinator can hurt query performance because its resources are needed for scheduling and monitoring.

## Execution Ladder

| Level | Meaning |
|-------|---------|
| Statement | The SQL text |
| Query | Statement plus stages, tasks, splits, connectors and other components |
| Stage | Coordinator-side plan hierarchy; "stages themselves don't run on Trino workers" |
| Task | A stage is implemented as tasks distributed over workers |
| Split | A section of a larger data set; the coordinator asks the connector for all splits of a table |
| Driver | Lowest level of parallelism; one input, one output |
| Operator | Consumes, transforms, produces data (TableScan, filter, ...) |
| Exchange | Moves data between nodes for different stages, via output buffers and exchange clients |

## Why Is My Query Slow

Each step is grounded in the Iceberg / task property docs; check in order.

1. **Split planning is coordinator work.** Knobs: `iceberg.split-manager-threads`, `iceberg.planning-threads` (both default 2x coordinator processors), `iceberg.metadata.parallelism` (default `8`), `iceberg.minimum-assigned-split-weight` (default `0.05`; a low value may help tables with small files).
2. **Too many small files** -> too many splits. Fix: `optimize` ([table-maintenance](../patterns/table-maintenance.md)).
3. **Too many manifests** -> slow scan planning. Fix: `optimize_manifests`.
4. **Per-node parallelism**: `task.concurrency` (default physical CPUs, min 2, max 32, power of two; session `task_concurrency`); `task.max-worker-threads` (default `Node CPUs * 2`; too high may cause context switching).
5. **Pushdown lost** on federated catalogs: see [federation](federation.md). If an operator (`Aggregate`, `Join`) still appears in `EXPLAIN`, Trino is doing that work, not the source.
6. **Statistics missing**: Iceberg CBO relies on `ANALYZE`; `iceberg.table-statistics-enabled` and `iceberg.extended-statistics.collect-on-write` default `true`. On JDBC catalogs missing stats disables join pushdown.

Inference, not quoted from the docs: on a single node exchanges are local, so shuffle is cheap relative to a real cluster and the dominant costs are object-storage reads and JVM heap pressure.

## Connectors and Catalogs

- A connector adapts Trino to a data source; every catalog file must set `connector.name`.
- The properties file name is the catalog name: `etc/example.properties` -> catalog `example`.
- Names are always `catalog.schema.table`; one cluster can hold many catalogs, even in one SQL query (the basis of [federation](federation.md)).
- In the official image, catalog files go in `/etc/trino/catalog/<name>.properties`.

## Runtime Requirement

Trino 484 requires 64-bit **Java 25, minimum 25.0.1**. "Earlier versions such as Java 8, Java 11, Java 17, Java 21 or Java 24 do not work. Newer versions such as Java 26 are not supported." Recommended JDK: Eclipse Temurin (used by the Docker image, tag `trinodb/trino:484`).

## Common Mistakes

### Wrong

```text
Base image on JDK 21 running trino-server-484  ->  will not run
Treating Trino as the system of record for table durability
```

### Correct

```text
JDK 25.0.1+ (or the official trinodb/trino:484 image)
Snapshot retention / backups handled at Iceberg, catalog and object-store level
```

## Related

- [memory-and-spill](memory-and-spill.md)
- [iceberg-connector](iceberg-connector.md)
- [catalog-configuration](../patterns/catalog-configuration.md)
