# Confluent Compatibility

> **Purpose**: ccompat API path and semantics, the 2.x -> 3.x wire-format default flip, removed `as-confluent`, gaps, subject naming
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

Flink's `avro-confluent` format needs the schema id **in the payload**: magic byte `0x0` + 4-byte big-endian id. Whether Apicurio writes that framing depends on serde defaults, which **flipped between majors**. The "obvious" 2.x fix (`as-confluent=true`) was removed in 3.x; the right 3.x action is to write no wire-format config at all.

## The Default Flip

| Default | Apicurio 2.x | Apicurio 3.x |
|---------|--------------|--------------|
| `apicurio.registry.headers.enabled` | `true` (id in Kafka headers, NOT payload) | `false` (id in payload) |
| Id handler | `DefaultIdHandler` (8 byte) | `Default4ByteIdHandler` (4 byte) |
| `apicurio.registry.use-id` | `globalId` | `contentId` |
| Confluent wire format by default | **No** | **Yes** |

- 2.x with only `url` + `auto-register` produces a stream Flink cannot deserialize: the id is in headers and is 8 bytes.
- 2.x remedy: `as-confluent=true`, `headers.enabled=false`, `use-id=contentId`.
- **3.x removed `as-confluent`.** Migration guide: "Confluent ID handler | `ENABLE_CONFLUENT_ID_HANDLER` (optional convenience property) | **Removed**". Corroborated by zero case-insensitive `confluent` hits in 3.x `SerdeConfig.java` and `Legacy4ByteIdHandler` no longer existing (3.x has `Default4ByteIdHandler`, `Legacy8ByteIdHandler`, `OptimisticFallbackIdHandler`).
- On 3.x it is dead config. It is **most likely silently ignored** (3.x reads a map, not 2.x's strict `ConfigDef`). This is a **high-confidence inference, not verified**.

## Wire Format (by construction, not run)

```java
// Apicurio 3.x AbstractSerializer.writeRecord
out.write(MAGIC_BYTE);                       // 0x0
idHandler.writeId(ref, out);                 // Default4ByteIdHandler: ByteBuffer.allocate(4).putInt(id)

// Flink ConfluentSchemaRegistryCoder
out.write(CONFLUENT_MAGIC_BYTE);             // 0
ByteBuffer.allocate(4).putInt(registeredId); // read: readInt()
```

Both are big-endian, so byte-identical. This is confirmed from source construction; no empirical run was done.

## ccompat Path and `id` Semantics

- Base path `/apis/ccompat/v7`, confirmed (`"x-codegen-contextRoot": "/apis/ccompat/v7"` in the shipped OpenAPI spec). v7 is the only version served by both majors (2.x = v6+v7, 3.x = v7+v8). The claim that the path differs between majors is **refuted**.
- Default `apicurio.ccompat.legacy-id-mode.enabled=false`: Confluent `id` maps to `contentId`. This matches 3.x's serde `contentId`, so Flink's `getById` (`GET /schemas/ids/{id}`) resolves correctly.
- **Danger**: `legacy-id-mode.enabled=true` maps `id` to `globalId` while the serde writes `contentId`; Flink then resolves the wrong schema or 404s (inferred from the two verified facts). Keep `false`.
- Other config: `apicurio.ccompat.max-subjects` (default 1000); `apicurio.ccompat.group-concat.enabled` (subject `orders:order-placed` -> group `orders`, artifact `order-placed`).

## Subject Naming

Apicurio's `TopicIdStrategy` (the Kafka-serde default) gives artifactId `<topic>-value` / `<topic>-key` in the `default` group, so the ccompat subject is `<topic>-value`: identical to Confluent `TopicNameStrategy` and Flink's default. No configuration needed. When Flink is only a **source**, subject is irrelevant: deserialization is id-driven.

## ccompat Gaps

| Area | Behaviour |
|------|-----------|
| Exporters / Schema Linking | `GET /exporters` returns `[]`, others `operationNotSupported` |
| KEK / DEK | 404 |
| Cluster Metadata | 404 |
| Data Contracts metadata/ruleSet | Accepted, **not enforced or stored** |
| Compatibility check, no rule configured | **Silently checks BACKWARD only** (registration does not) |
| Avro schema output | Compact single-line JSON |

## Common Mistakes

### Wrong

```json
"value.converter.apicurio.registry.as-confluent": "true"
```

Adding this to a 3.x setup: removed property, likely silently ignored, and it signals a 2.x recipe was copied.

### Correct

```json
"value.converter": "io.apicurio.registry.utils.converter.AvroConverter",
"value.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v3"
```

Pin 3.x; the defaults are already correct.

## Related

- [registry-architecture](registry-architecture.md)
- [../patterns/debezium-avro.md](../patterns/debezium-avro.md)
- [../patterns/flink-avro-confluent.md](../patterns/flink-avro-confluent.md)
