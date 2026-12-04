# Realtime Aggregation

> **Purpose**: 1-minute AggregatingMergeTree rollup, SimpleAggregateFunction vs AggregateFunction, Grafana read query
> **Confidence**: 0.85
> **MCP Validated**: 2026-12-03

## Overview

For a sub-second Grafana dashboard, roll raw events into 1-minute buckets with an incremental MV into an `AggregatingMergeTree`. The MV reads the raw MergeTree table (a chained MV), keeping one Kafka consumer and letting the rollup be rebuilt from stored raw data; the Kafka page's own example aggregates directly off the Kafka table, also documented. The Grafana query is derived, not doc-quoted.

## The Pattern

```sql
-- ============================================================
-- Rollup table: SimpleAggregateFunction for sum/max, AggregateFunction for uniq/quantiles
-- ============================================================
CREATE TABLE otel.api_requests_1m
(
    bucket        DateTime('UTC'),
    service       LowCardinality(String),
    route         LowCardinality(String),
    status_class  UInt8,
    requests      SimpleAggregateFunction(sum, UInt64),
    errors        SimpleAggregateFunction(sum, UInt64),
    duration_sum  SimpleAggregateFunction(sum, UInt64),
    duration_max  SimpleAggregateFunction(max, UInt32),
    latency_q     AggregateFunction(quantiles(0.5, 0.9, 0.99), UInt32),
    uniq_users    AggregateFunction(uniq, String)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMM(bucket)
ORDER BY (service, route, status_class, bucket)
TTL bucket + INTERVAL 90 DAY DELETE;      -- 90 days: lab choice

-- ============================================================
-- MV: -State combinators for AggregateFunction columns
-- ============================================================
CREATE MATERIALIZED VIEW otel.api_requests_1m_mv TO otel.api_requests_1m AS
SELECT
    toStartOfMinute(ts)                          AS bucket,
    service, route,
    toUInt8(intDiv(status_code, 100))            AS status_class,
    count()                                      AS requests,
    countIf(status_code >= 500)                  AS errors,
    sum(duration_ms)                             AS duration_sum,
    max(duration_ms)                             AS duration_max,
    quantilesState(0.5, 0.9, 0.99)(duration_ms)  AS latency_q,
    uniqState(user_id)                           AS uniq_users
FROM otel.api_requests
GROUP BY bucket, service, route, status_class;
```

```sql
-- ============================================================
-- Grafana read query: plain sum() for Simple*, -Merge for AggregateFunction
-- ============================================================
SELECT
    bucket                                        AS time,
    service,
    sum(requests)                                 AS requests,
    sum(errors) / nullIf(sum(requests), 0)        AS error_rate,
    sum(duration_sum) / nullIf(sum(requests), 0)  AS avg_ms,
    quantilesMerge(0.5, 0.9, 0.99)(latency_q)[2]  AS p90_ms,
    uniqMerge(uniq_users)                         AS users
FROM otel.api_requests_1m
WHERE $__timeFilter(bucket)       -- macro argument form not verified; see below
  AND service IN ($service)
GROUP BY time, service
ORDER BY time;
```

## Notes

- **Read asymmetry is the main trap:** `SimpleAggregateFunction` columns use plain `sum()`/`max()`; `AggregateFunction` columns need `-Merge`. Selecting an `AggregateFunction` column raw returns implementation-specific binary.
- Use `SimpleAggregateFunction` for `sum`/`min`/`max`/`any` (better performance, same type); `AggregateFunction` for `uniq`, `quantiles`, `avg` (rule of thumb from the docs' semantics).
- Rows merge only at background merge time, so always `GROUP BY` at read time.
- Time bucketing: `toStartOfMinute`, `toStartOfFiveMinutes` (v22.6.0), `toStartOfInterval(value, INTERVAL x unit)` (v20.1.0; aliases `date_bin`, `time_bucket`), `dateTrunc`.
- `LowCardinality` for `service`/`route`/`method`/`severity`; not for `trace_id`/`user_id` (high cardinality; docs: worse above ~100k distinct).
- Grafana plugin: `grafana-clickhouse-datasource` (Grafana Labs, Apache-2.0). Only `$__timeFilter` is doc-named; `$__fromTime`/`$__toTime` and `$__timeInterval` are UNVERIFIED; confirm macro syntax in the plugin docs. Ad hoc filters need ClickHouse 22.7+ (plugin v2.0+).
- `SummingMergeTree` suffices for counters only; `Null` + MV if raw events need not be stored.

## Quick Reference

| Column kind | Write | Read |
|-------------|-------|------|
| `SimpleAggregateFunction(sum, T)` | `sum(x)` | `sum(col)` |
| `AggregateFunction(uniq, T)` | `uniqState(x)` | `uniqMerge(col)` |
| `AggregateFunction(quantiles(...), T)` | `quantilesState(...)(x)` | `quantilesMerge(...)(col)` |

## Related

- [materialized-views](../concepts/materialized-views.md)
- [mergetree-engines](../concepts/mergetree-engines.md)
- [kafka-ingestion](kafka-ingestion.md)
