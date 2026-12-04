# Apicurio Registry Knowledge Base

> **Purpose**: Apicurio Registry 3.x as the Apache-2.0 schema registry for the Debezium -> Kafka -> Flink Avro path, including the 2.x -> 3.x wire-format default flip
> **MCP Validated**: 2026-12-03

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [registry-architecture.md](concepts/registry-architecture.md) | Data model, API surfaces 2.x vs 3.x, images, storage, env vars, ports, licence |
| [confluent-compatibility.md](concepts/confluent-compatibility.md) | ccompat path, `id` semantics, the wire-format default flip, `as-confluent` removal, gaps |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [debezium-avro.md](patterns/debezium-avro.md) | Debezium 3.x Connect + Apicurio `AvroConverter`, bundled image, Debezium doc defects |
| [flink-avro-confluent.md](patterns/flink-avro-confluent.md) | Flink 2.3 SQL `avro-confluent` reading the unwrapped CDC stream, subject rules, licence trap |

---

## Headline

Pin Apicurio **3.x** and write **no serde wire-format config**. 3.x defaults (`headers.enabled=false`, 4-byte id handler, `use-id=contentId`) already emit the Confluent wire format Flink needs. On 2.x the id goes in Kafka headers and Flink cannot read it. Do not add `apicurio.registry.as-confluent=true` to a 3.x setup: it was removed.

## Quick Reference

See [quick-reference.md](quick-reference.md).

Related domain: [streaming](../streaming/concepts/kafka-fundamentals.md) (Kafka, Schema Registry overview) and [CDC patterns](../streaming/patterns/cdc-patterns.md).

## Agent Usage

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| `@streaming-engineer` | patterns/debezium-avro.md, patterns/flink-avro-confluent.md | Connector converter config, Flink DDL |
| `@data-contracts-engineer` | concepts/confluent-compatibility.md, concepts/registry-architecture.md | Compatibility rules, ccompat gaps, data-contract enforcement limits |

No Apicurio specialist agent exists; the agents above are the closest fit.
