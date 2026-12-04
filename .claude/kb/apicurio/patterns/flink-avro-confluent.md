# Flink avro-confluent with Apicurio

> **Purpose**: Flink 2.3 SQL reading Apicurio-registered Avro via ccompat, avro vs debezium-avro-confluent, subject rules, licence
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

Flink's `avro-confluent` format implements Confluent framing itself and resolves schemas via `getById(id)` against the ccompat base path. Against Apicurio 3.x defaults this works untouched; the byte-level match is established from source, **not by an empirical run**. Because `ExtractNewRecordState` unwraps the envelope at the connector, Flink reads a plain insert-only stream with `avro-confluent`, **not** `debezium-avro-confluent`.

## The Pattern

```sql
-- =============================================
-- 1. Plain insert-only stream (lab default)
--    Adapted from the research DDL; not run.
-- =============================================
CREATE TABLE customers (
  id    INT,
  name  STRING,
  email STRING
) WITH (
  'connector' = 'kafka',
  'topic' = 'inventory.public.customers',
  'properties.bootstrap.servers' = 'kafka:9092',
  'properties.group.id' = 'flink-customers',
  'scan.startup.mode' = 'earliest-offset',
  'value.format' = 'avro-confluent',
  'value.avro-confluent.url' = 'http://apicurio:8080/apis/ccompat/v7'
);
```

Column list must match the unwrapped value schema (assumption: the SMT yields the row columns). Key handling: to read the key too, add `'key.format' = 'avro-confluent'` and `'key.avro-confluent.url'`, plus `'value.fields-include' = 'EXCEPT_KEY'` (pattern from the research's envelope DDL).

```sql
-- =============================================
-- 2. Flink as a sink (subject matters only on write)
-- =============================================
'value.avro-confluent.subject' = 'customers_enriched-value'
-- redundant for the kafka connector (default <topic>-value); required for e.g. filesystem
```

## avro-confluent vs debezium-avro-confluent

| Format | Use when |
|--------|----------|
| `avro-confluent` | Plain records (this lab: SMT-unwrapped) |
| `avro-confluent` on a raw envelope | You declare and unnest `before`/`after`/`op`/`source` yourself |
| `debezium-avro-confluent` | Envelope reaches Flink intact; Flink maps `op` to a changelog (`+I/-U/+U/-D`) |

`debezium-avro-confluent` would need an upsert-capable sink; the lab's append-only Bronze deliberately avoids that. Both formats use the same Confluent framing, so both work against ccompat. `schema-include` exists only for `debezium-json`, not for Avro formats.

## Options

`avro-confluent.url` (required), `.subject`, `.schema`, `.properties`, `.basic-auth.credentials-source`, `.basic-auth.user-info`, `.bearer-auth.credentials-source`, `.bearer-auth.token`, `.ssl.keystore.*`, `.ssl.truststore.*`. There is no `schema-registry.subject`. With `kafka`/`upsert-kafka` the subject defaults to `<topic>-value` / `<topic>-key`. Dependencies: `flink-avro-confluent-registry:2.3.0` + `flink-avro:2.3.0`, or the SQL jar `flink-sql-avro-confluent-registry-2.3.0.jar` in `lib/` (Maven builds need `https://packages.confluent.io/maven/`).

## Predicted Gotchas (reasoned, not run)

1. Apicurio 2.x: id in headers, 8 bytes; Flink fails with a garbage id or "Could not find schema with id".
2. `legacy-id-mode.enabled=true` on 3.x: wrong schema or 404.
3. Do not assume the ccompat `id` equals a `globalId`.
4. ccompat returns compact single-line Avro JSON; byte-compare against `.avsc` fails.

## Licensing

Apicurio Registry: Apache-2.0. Confluent `schema-registry` root LICENSE is a split notice; per module:

| Module | Licence |
|--------|---------|
| avro-converter, avro-data, avro-serializer, client, schema-serializer, schema-converter | Apache-2.0 |
| core (server), protobuf-converter, json-schema-converter | Confluent Community License v1.0 |

The Avro path is licence-clean; the **trap is Protobuf / JSON Schema**. Flink's `flink-avro-confluent-registry` depends on `io.confluent:kafka-schema-registry-client` (Apache-2.0), so the lab cannot claim "zero Confluent code". `kafka-connect-avro-converter` is not on Maven Central (Confluent repo only), which may breach an OSS-only sourcing policy. Licences were read at `master`, not a pinned tag.

## Quick Reference

| Item | Value |
|------|-------|
| ccompat URL | `http://apicurio:8080/apis/ccompat/v7` |
| Framing | `0x0` + 4-byte big-endian id |
| Subject (default) | `<topic>-value` |
| Source-only job | Subject irrelevant |

## Related

- [debezium-avro](debezium-avro.md)
- [../concepts/confluent-compatibility](../concepts/confluent-compatibility.md)
- [../../streaming/concepts/kafka-fundamentals.md](../../streaming/concepts/kafka-fundamentals.md)
