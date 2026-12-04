# Kafka Table Engine

> **Purpose**: Consuming-stream semantics, settings, virtual columns, AvroConfluent, error handling, consumer monitoring
> **Confidence**: 0.92
> **MCP Validated**: 2026-12-03

## Overview

The Kafka engine is a **consuming stream**, not storage. Docs: "the engine by design only permits one-time retrieval ... Data can't, in effect, be re-read without resetting these offsets." A query on the table consumes data and advances the consumer offset. To persist data you attach a materialized view: "Trigger-based materialized views natively provide this functionality ... The `TO` clause determines the destination of the data - typically a table of the Merge Tree family." For self-hosted ClickHouse the docs say: "This is the recommended option if you're self-hosting ClickHouse and need a low entry barrier option." (ClickPipes is the Cloud recommendation.)

## Settings

Required: `kafka_broker_list`, `kafka_topic_list`, `kafka_group_name`, `kafka_format`.

| Setting | Default |
|---------|---------|
| `kafka_num_consumers` | 1 |
| `kafka_max_block_size` | `max_insert_block_size` |
| `kafka_flush_interval_ms` | `stream_flush_interval_ms` (7500 ms) |
| `kafka_skip_broken_messages` | 0 |
| `kafka_thread_per_consumer` | 0 |
| `kafka_handle_error_mode` | `default` |
| `kafka_consumer_reschedule_ms` | 500 |
| `kafka_schema_registry_skip_bytes` | 0 (range 0-255) |

- Total consumers across a cluster cannot exceed topic partitions; extra consumers are not free (buffers, threads).
- Inserts are linearized in a single thread unless `kafka_thread_per_consumer` is set to 1.
- To change Kafka settings, drop and recreate the Kafka table; the MV needs no change. Pause with `DETACH TABLE <mv>`.
- Delivery is **at-least-once** (integration guide); duplicates are possible in rare cases.
- Durability: consumed rows can be lost without an error if the page cache is dropped before the part is fsynced; docs recommend `fsync_after_insert = 1` and `fsync_part_directory = 1` on target tables.

## Virtual Columns

Always available: `_topic`, `_key`, `_offset`, `_timestamp`, `_timestamp_ms`, `_partition`, `_headers.name`, `_headers.value`.

**Gated:** `_raw_message` and `_error` exist only with `kafka_handle_error_mode = 'stream'` and are "filled only when parsing fails".

| `kafka_handle_error_mode` | Effect |
|---------------------------|--------|
| `default` | Exception on parse failure; stalls the stream |
| `stream` | Message and error go to `_raw_message` / `_error` |
| `dead_letter_queue` | Error data saved to `system.dead_letter_queue` |

## AvroConfluent

```sql
kafka_format = 'AvroConfluent',
format_avro_schema_registry_url = 'http://apicurio:8080/apis/ccompat/v7'
```

`format_avro_schema_registry_url` is a **format** setting, not `kafka_*`, and is **not listed on the Kafka engine page**; it goes in the same `SETTINGS` block. The format works with "the Confluent Schema Registry (or API-compatible services)" — Apicurio is never named in ClickHouse docs; compatibility rests on that phrase. Registry timeouts default to 1 s. `input_format_avro_allow_missing_fields` and `input_format_avro_null_as_default` default to 0 (matter for schema evolution). Unsupported Avro logical types: `time-millis`, `time-micros`, `duration`.

## Monitoring and Lag

`system.kafka_consumers` (build must include Kafka: `SELECT value FROM system.build_options WHERE name = 'USE_RDKAFKA'`) exposes assignments, `assignments.current_offset`, `assignments.intent_size`, exceptions, polls, commits and rebalance counters. It has **no lag metric**. Lag = high-watermark minus `current_offset`, and the watermark must come from Kafka itself. Use this table for assignment, rebalance and exception health; get lag from Kafka tooling. Connection/auth errors are not returned by DDL; check `clickhouse-server.err.log`.

## Quick Reference

| Need | Do |
|------|----|
| Persist | MV `TO` MergeTree |
| Read twice | Second table with a different `kafka_group_name` |
| Bad messages | `kafka_handle_error_mode='stream'` + dead-letter MV |
| Throughput | `kafka_max_block_size`, consumers <= partitions |

## Common Mistakes

### Wrong

```sql
SELECT * FROM otel.api_requests_queue;   -- consumes messages; they are gone
SELECT _error FROM q;                    -- fails: column absent without 'stream' mode
```

### Correct

```sql
-- read the MV's target table, never the Kafka table
SELECT * FROM otel.api_requests WHERE ts > now() - INTERVAL 5 MINUTE;
```

## Related

- [kafka-ingestion](../patterns/kafka-ingestion.md)
- [materialized-views](materialized-views.md)
- [Kafka fundamentals](../../streaming/concepts/kafka-fundamentals.md)
- [Apicurio](../../apicurio/index.md)
