# Materialized Views

> **Purpose**: Insert-trigger semantics, TO clause, POPULATE, chaining, -State/-Merge, refreshable MVs
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

Docs: "Materialized views in ClickHouse are implemented more like insert triggers." The view query runs only on each freshly inserted block. Updates, deletes or dropped partitions in the source "does not change the materialized view". Without `POPULATE`, the view holds only data inserted after creation: **no backfill**.

## TO Clause vs Inner Table

- Without `TO`, you must give `ENGINE` and ClickHouse creates a hidden `.inner.*` table.
- With `TO`, `CREATE OR REPLACE` replaces "only the view definition; the target table and its data are unaffected."
- Without `TO`, `CREATE OR REPLACE` drops the inner table and its data (unless `POPULATE`).
- With `TO` you can `DETACH` the view, `ALTER` the target, then `ATTACH`.

Prefer `TO` always: the target is independently alterable, backfillable and droppable.

## POPULATE

- Atomic by default for MergeTree-family and `Memory` sources (`materialized_views_populate_atomically = 1`).
- Caveats: "It is not a cluster-wide guarantee" (other replicas / distributed writes "can still be missed or duplicated"); for any source **other than** MergeTree family and `Memory`, rows inserted during population "can be missed or duplicated".
- A **Kafka engine table is such a source: never `POPULATE` over one.**
- Cannot combine with `REFRESH`; unsupported in ClickHouse Cloud and, by default, in `Replicated` databases.
- Safe backfill (derived): create the MV with `TO` and no `POPULATE`, then run a bounded `INSERT INTO target SELECT ... WHERE ts < <mv_creation_time>`.

## Chaining and Fan-out

- The Kafka engine page's own example aggregates straight off the Kafka table into a `SummingMergeTree`.
- Several MVs on one source (e.g. data MV + dead-letter MV) and an MV on another MV's target follow from insert-trigger semantics. An MV on a `Null` table still receives rows.
- Ordering and atomicity across multiple MVs on one insert: **UNVERIFIED** — not asserted here.

## -State / -Merge

Write with `sumState`, `uniqState`, `quantilesState` into `AggregateFunction(...)` columns of an `AggregatingMergeTree`; read with `sumMerge`, `uniqMerge`, `quantilesMerge` plus `GROUP BY`. `AggregateFunction` values are implementation-specific binary. `SimpleAggregateFunction` columns (e.g. `sum`, `max`) read with plain `sum()` / `max()`. Full example: [realtime-aggregation](../patterns/realtime-aggregation.md).

## Refreshable MVs

- `REFRESH EVERY|AFTER interval` (or `DEPENDS ON`) re-runs the query over the **full** dataset on a schedule; new source data is not pushed. `APPEND` adds rows instead of replacing.
- **Production ready as of 24.10** (official 2024 changelog: "Refreshable materialized views are production ready.").
- Monitor with `system.view_refreshes`. Without Keeper coordination, refresh state is lost across a restart and all views may refresh at once.
- Lab use: periodic full re-read of Iceberg for a drill-down cache, never the Kafka hot path.

## Quick Reference

| Kind | Trigger | Backfills | Use |
|------|---------|-----------|-----|
| Incremental MV | Each insert block | No | Hot path, rollups |
| Refreshable MV | Schedule | Full re-run | Periodic recompute |

## Common Mistakes

### Wrong

```sql
CREATE MATERIALIZED VIEW mv ENGINE = MergeTree ORDER BY ts POPULATE
AS SELECT * FROM kafka_queue;     -- POPULATE over Kafka; implicit .inner. table
```

### Correct

```sql
CREATE MATERIALIZED VIEW mv TO target AS SELECT ... FROM kafka_queue;
```

## Related

- [kafka-engine](kafka-engine.md)
- [mergetree-engines](mergetree-engines.md)
- [kafka-ingestion](../patterns/kafka-ingestion.md)
