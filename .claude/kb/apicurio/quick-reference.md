# Apicurio Quick Reference

> **Purpose**: Fast lookup of paths, classes, properties, ports and defaults for Apicurio Registry 3.x (with 2.x deltas)
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Current Release

3.3.6 (2026-11-27); 3.3.x is GA. `main` declares `3.4.0-SNAPSHOT`.

## Endpoints

| Use | Path | Notes |
|-----|------|-------|
| Confluent-compatible (ccompat) | `/apis/ccompat/v7` | Served by 2.x (v6+v7) and 3.x (v7+v8); most version-robust |
| Native API, 3.x | `/apis/registry/v3` | Primary on 3.x |
| Native API, 2.x | `/apis/registry/v2` | Primary on 2.x; compatibility surface on 3.x |
| API docs | `:8080/apis` | |
| Health | `:9000/health/ready` | Management port, NOT 8080 |
| Metrics | `:9000/metrics` | Prometheus format |

## Key Classes and Properties

| Item | Value |
|------|-------|
| Debezium converter | `io.apicurio.registry.utils.converter.AvroConverter` |
| Apicurio JSON converter | `ExtJsonConverter` (not `JsonConverter`) |
| Real properties | `apicurio.registry.{url,auto-register,find-latest,artifact-resolver-strategy,headers.enabled,use-id}` |
| WRONG property (Debezium docs) | `apicurio.use-id` |
| Removed in 3.x | `apicurio.registry.as-confluent` |
| Flink format | `avro-confluent` (+ `.url`, `.subject`, `.basic-auth.*`) |

## Wire-Format Defaults (the flip)

| Default | 2.x | 3.x |
|---------|-----|-----|
| `headers.enabled` | `true` (id in headers) | `false` (id in payload) |
| Id handler | `DefaultIdHandler` (8 byte) | `Default4ByteIdHandler` (4 byte) |
| `use-id` | `globalId` | `contentId` |
| Confluent wire format by default | No | Yes |

## Images and Env

| Item | 3.x | 2.x |
|------|-----|-----|
| Backend image | `apicurio/apicurio-registry` (single) | `-mem`, `-sql`, `-kafkasql` |
| UI | `apicurio/apicurio-registry-ui` (separate) | `/ui` on same app |
| Env prefix | `APICURIO_*` (2.x names ignored) | `REGISTRY_*` |
| Storage select | `APICURIO_STORAGE_KIND` (unset=mem, `sql`, `kafkasql`) | by image |

Secrets: append `_FILE` to any env var name (e.g. `APICURIO_DATASOURCE_PASSWORD_FILE`).

## Debezium Images

Debezium 3.7 and 3.8 Connect images bundle Apicurio 3.2.5 converters. Set `ENABLE_APICURIO_CONVERTERS=true` or just `APICURIO_REGISTRY=<url>`.

## Licences

| Component | Licence |
|-----------|---------|
| Apicurio Registry | Apache-2.0 |
| Confluent avro-converter, avro-serializer, client, schema-serializer, schema-converter | Apache-2.0 |
| Confluent `core` (server), protobuf-converter, json-schema-converter | Confluent Community License v1.0 |

(Confluent licences read at `master`, not a pinned tag.)

## Danger Settings

| Setting | Effect |
|---------|--------|
| `apicurio.ccompat.legacy-id-mode.enabled=true` | ccompat `id` -> `globalId` while serde writes `contentId`; breaks Flink |
| `APICURIO_DISABLE_APIS=/apis/ccompat/.*` | Disables ccompat; do not set in this lab |
| `auto-register` left at default `false` | First record finds no artifact (failure mode inferred) |

## Related

- [index](index.md)
- [confluent-compatibility](concepts/confluent-compatibility.md)
- [../streaming/concepts/kafka-fundamentals.md](../streaming/concepts/kafka-fundamentals.md)
