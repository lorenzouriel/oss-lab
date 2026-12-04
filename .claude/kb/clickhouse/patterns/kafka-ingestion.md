# Kafka Ingestion

> **Purpose**: Kafka engine → MATERIALIZED VIEW → MergeTree, Avro via Apicurio, dead-letter MV, compose, memory caps
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

The Kafka engine is a consuming stream (reading advances offsets), so data must be captured by an MV that writes `TO` a MergeTree table. Lab context: Kafka 4.0 topics carry Avro with schemas in Apicurio's Confluent-compatible endpoint; ClickHouse is the hot-path serving layer (Trino owns history). The DDL is composed from documented pieces; names and the 14-day TTL are lab choices.

## The Pattern

```sql
-- ============================================================
-- 1) TARGET: durable MergeTree table
-- ============================================================
CREATE DATABASE IF NOT EXISTS otel;

CREATE TABLE otel.api_requests
(
    ts DateTime64(3, 'UTC'),
    service LowCardinality(String),
    route LowCardinality(String),
    method LowCardinality(String),
    status_code UInt16,
    duration_ms UInt32,
    trace_id String,
    user_id String,
    kafka_topic LowCardinality(String),
    kafka_partition UInt64,
    kafka_offset UInt64
)
ENGINE = MergeTree
PARTITION BY toYYYYMM(ts)            -- docs: nothing more granular than month in most cases
ORDER BY (service, route, ts)
TTL toDateTime(ts) + INTERVAL 14 DAY DELETE;

-- ============================================================
-- 2) CONSUMER: Kafka engine table. NEVER SELECT from it.
-- ============================================================
CREATE TABLE otel.api_requests_queue
(
    ts DateTime64(3, 'UTC'), service String, route String, method String,
    status_code UInt16, duration_ms UInt32, trace_id String, user_id String
)
ENGINE = Kafka()
SETTINGS
    kafka_broker_list = 'kafka:9092',
    kafka_topic_list = 'otel.api.requests',
    kafka_group_name = 'clickhouse-api-requests',
    kafka_format = 'AvroConfluent',
    format_avro_schema_registry_url = 'http://apicurio:8080/apis/ccompat/v7',
    kafka_num_consumers = 1,            -- must be <= topic partitions
    kafka_max_block_size = 100000,
    kafka_flush_interval_ms = 1000,     -- default is 7500; lab choice for fresher dashboards
    kafka_handle_error_mode = 'stream'; -- REQUIRED for _error / _raw_message

-- ============================================================
-- 3) MV: the insert trigger that persists the stream
-- ============================================================
CREATE MATERIALIZED VIEW otel.api_requests_mv TO otel.api_requests AS
SELECT ts, service, route, method, status_code, duration_ms, trace_id, user_id,
       _topic AS kafka_topic, _partition AS kafka_partition, _offset AS kafka_offset
FROM otel.api_requests_queue
WHERE _error = '';

-- ============================================================
-- 4) Dead-letter MV (needs kafka_handle_error_mode='stream')
-- ============================================================
CREATE TABLE otel.api_requests_errors
(
    ts DateTime DEFAULT now(), topic LowCardinality(String),
    partition UInt64, offset UInt64, raw_message String, error String
)
ENGINE = MergeTree ORDER BY (topic, partition, offset)
TTL ts + INTERVAL 7 DAY DELETE;

CREATE MATERIALIZED VIEW otel.api_requests_errors_mv TO otel.api_requests_errors AS
SELECT now() AS ts, _topic AS topic, _partition AS partition, _offset AS offset,
       _raw_message AS raw_message, _error AS error
FROM otel.api_requests_queue
WHERE _error != '';
```

```sql
-- ============================================================
-- Health: assignment/rebalance/exception state (NO lag column exists)
-- ============================================================
SELECT table, consumer_id, assignments.partition_id, assignments.current_offset,
       num_messages_read, last_poll_time, last_commit_time,
       num_rebalance_assignments, exceptions.text
FROM system.kafka_consumers;
-- Lag = Kafka high-watermark - current_offset; get the watermark from Kafka tooling.
```

```yaml
# ============================================================
# Compose fragment (pin a concrete tag; no-auth lab only)
# ============================================================
clickhouse:
  image: clickhouse/clickhouse-server:latest
  ports: ["8123:8123", "9000:9000"]   # HTTP / native
  environment:
    CLICKHOUSE_SKIP_USER_SETUP: "1"
  ulimits:
    nofile: { soft: 262144, hard: 262144 }
  volumes:
    - ./ch_data:/var/lib/clickhouse
    - ./ch_logs:/var/log/clickhouse-server
    - ./ch_config/config.d:/etc/clickhouse-server/config.d
    - ./ch_config/users.d:/etc/clickhouse-server/users.d
```

```xml
<!-- ============================================================ -->
<!-- Memory caps. VALUES ARE LAB CHOICES, NOT DOC RECOMMENDATIONS -->
<!-- ============================================================ -->
<!-- config.d/memory.xml (docs defaults: ratio 0.9, max_server_memory_usage 0) -->
<clickhouse><max_server_memory_usage_to_ram_ratio>0.6</max_server_memory_usage_to_ram_ratio></clickhouse>
<!-- users.d/limits.xml (docs default: max_memory_usage 0 = unlimited) -->
<clickhouse><profiles><default>
  <max_memory_usage>4000000000</max_memory_usage>
  <max_execution_time>30</max_execution_time>
</default></profiles></clickhouse>
```

## Operational Notes

- Change Kafka settings: drop and recreate the Kafka table; leave the MV. Pause: `DETACH TABLE otel.api_requests_mv`.
- If the Apicurio payload prefix differs from Confluent's, use `kafka_schema_registry_skip_bytes` (0-255).
- At-least-once delivery: duplicates are possible; use `ReplacingMergeTree` with `FINAL`/`GROUP BY` only if that matters.
- Durability: consider `fsync_after_insert = 1` and `fsync_part_directory = 1` on the target (accepted risk in a lab).
- Port 9009 is not in the Docker docs: UNVERIFIED. Only the `default` user without password is localhost-only; `CLICKHOUSE_SKIP_USER_SETUP=1` lifts that.

## Quick Reference

| Step | Object |
|------|--------|
| Consume | `Kafka()` table (`_queue`) |
| Persist | MV `TO` MergeTree |
| Bad rows | MV on `_error != ''` |
| Monitor | `system.kafka_consumers` + Kafka-side lag |

## Related

- [kafka-engine](../concepts/kafka-engine.md)
- [materialized-views](../concepts/materialized-views.md)
- [realtime-aggregation](realtime-aggregation.md)
- [Kafka fundamentals](../../streaming/concepts/kafka-fundamentals.md)
- [Apicurio](../../apicurio/index.md)
