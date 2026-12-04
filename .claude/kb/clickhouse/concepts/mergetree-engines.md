# MergeTree Engines

> **Purpose**: Parts and merges, sparse primary index, ORDER BY vs PRIMARY KEY, partitioning, TTL, engine variants
> **Confidence**: 0.92
> **MCP Validated**: 2026-12-03

## Overview

Every INSERT creates one or more immutable **data parts**, each sorted by the primary key. Background **merges** combine parts. Parts from different partitions are never merged, which is the mechanism behind the over-partitioning failure. `ENGINE = MergeTree()` takes no parameters; the meaningful clauses are `ORDER BY`, `PARTITION BY`, `PRIMARY KEY`, `SAMPLE BY`, `TTL`, `SETTINGS`.

## Sparse Primary Index

- One index mark per **granule**, not per row, so the index stays in memory.
- A granule is "the smallest indivisible data set that ClickHouse reads when selecting data."
- `index_granularity` defaults to **8192**.
- Point lookups are never free: a range read can return up to `index_granularity * 2` extra rows per block. The ORDER BY prefix is what buys the skip.

## ORDER BY and PRIMARY KEY

- `ORDER BY` implicitly defines the primary key. Specifying `PRIMARY KEY` as well is usually unnecessary.
- If given, `PRIMARY KEY` must be a **prefix** of the sorting key.
- Put the column you filter on first; put high-cardinality identifiers in `ORDER BY`, not `PARTITION BY`.
- Lab example (derived, not quoted): `ORDER BY (service, severity, ts)` — the dashboard filters service/severity then ranges on time.

## Partitioning

Docs: "Partitioning is primarily a data management technique, not a query optimization tool." "In most cases, you don't need a partition key." "generally you do not need a partition key more granular than by month." The page gives no maximum partition count.

Part limits (per **partition**): `parts_to_delay_insert` 1000 (INSERTs slowed), `parts_to_throw_insert` 3000 (`Too many parts`; was 300 before 23.6). Fix is batching (>= 1,000 rows, ideally 10k-100k), or `async_insert = 1` with `wait_for_async_insert = 1`; raising limits "does not address the cause". `max_parts_in_total` default: UNVERIFIED in English docs.

## TTL

- Column TTL resets values to type default; table TTL can DELETE, move parts, or aggregate with GROUP BY. Expression must be `Date`/`DateTime`.
- "TTL is evaluated during background merges, and not at insert time" — expired rows can still be visible.
- At most one DELETE rule; TTL GROUP BY must be a prefix of the primary key.
- `ttl_only_drop_parts` / `merge_with_ttl_timeout` defaults: UNVERIFIED.

## Engine Variants

| Engine | Behaviour | Caveat |
|--------|-----------|--------|
| `ReplacingMergeTree([ver [, is_deleted]])` | Keeps latest row per sorting key (highest `ver`) | "Data deduplication occurs only during a merge" — eventual |
| `SummingMergeTree([cols])` | Sums numeric columns per key | Non-key, non-summed columns keep an arbitrary value |
| `AggregatingMergeTree` | Merges `AggregateFunction` / `SimpleAggregateFunction` states | Read with `-Merge` + `GROUP BY` |
| `CollapsingMergeTree(Sign)` | Cancels +1/-1 row pairs | Needs stateful writer; `min`/`max` don't work |
| `Null` | Discards writes; attached MVs still receive rows | Reads return empty |

`is_deleted` requires `ver`. For large tables the docs say `FINAL` "is probably not the best option"; a business-logic `max()` + `GROUP BY` "can actually be more efficient". For this lab: `ReplacingMergeTree(ver)` fits replayed/duplicate events, `AggregatingMergeTree` the rollups, `SummingMergeTree` simple counters; CollapsingMergeTree is a poor fit for OTel-style signals. Keep raw data in plain `MergeTree` and use Summing only for aggregated output.

## Quick Reference

| Question | Answer |
|----------|--------|
| What is the primary key? | The `ORDER BY` unless `PRIMARY KEY` is a prefix override |
| Partition by tenant/service? | No — put it first in `ORDER BY` |
| Dedup guaranteed? | No — only at merge time |
| Drop raw firehose? | `Null` engine + MVs |

## Common Mistakes

### Wrong

```sql
CREATE TABLE t (...) ENGINE = MergeTree
PARTITION BY (service, toDate(ts))   -- many tiny partitions, parts never merge across them
ORDER BY ts;
SELECT count() FROM dedup_table;     -- ReplacingMergeTree without FINAL/GROUP BY
```

### Correct

```sql
CREATE TABLE t (...) ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)
ORDER BY (service, ts);
SELECT count() FROM dedup_table FINAL;   -- or GROUP BY the key with max(version)
```

## Related

- [materialized-views](materialized-views.md)
- [realtime-aggregation](../patterns/realtime-aggregation.md)
