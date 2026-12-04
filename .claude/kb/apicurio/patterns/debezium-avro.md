# Debezium Avro with Apicurio

> **Purpose**: Debezium 3.x Kafka Connect source with Apicurio AvroConverter, bundled-image activation, 2.x recipe, Debezium doc defects
> **Confidence**: 0.92
> **MCP Validated**: 2026-12-03

## Overview

Debezium 3.7 and 3.8 Connect images already bundle the Apicurio **3.2.5** converter distro (`APICURIO_VERSION=3.2.5` in `connect-base/3.{7,8}/Dockerfile`), so no JAR install is needed. The converter is 3.x, hence 3.x defaults apply and no wire-format config is required. The lab pairs this with the `ExtractNewRecordState` SMT so Flink sees a plain insert-only stream.

## The Pattern

```json
// =============================================
// 1. Debezium Postgres (pgoutput), Apicurio 3.x, unwrapped
// =============================================
{
  "name": "inventory-pg",
  "config": {
    "connector.class": "io.debezium.connector.postgresql.PostgresConnector",
    "database.hostname": "postgres",
    "database.port": "5432",
    "database.user": "debezium",
    "database.password": "dbz",
    "database.dbname": "inventory",
    "topic.prefix": "inventory",
    "plugin.name": "pgoutput",
    "slot.name": "debezium_inventory",
    "publication.autocreate.mode": "filtered",
    "table.include.list": "public.customers,public.orders",

    "schema.name.adjustment.mode": "avro",
    "field.name.adjustment.mode": "avro",

    "transforms": "unwrap",
    "transforms.unwrap.type": "io.debezium.transforms.ExtractNewRecordState",

    "key.converter": "io.apicurio.registry.utils.converter.AvroConverter",
    "key.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v3",
    "key.converter.apicurio.registry.auto-register": "true",
    "key.converter.apicurio.registry.find-latest": "true",

    "value.converter": "io.apicurio.registry.utils.converter.AvroConverter",
    "value.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v3",
    "value.converter.apicurio.registry.auto-register": "true",
    "value.converter.apicurio.registry.find-latest": "true"
  }
}
```

The same shape applies to SQL Server and MongoDB connectors (only `connector.class` and source settings change; not separately verified in the research). `auto-register` defaults to `false` on 3.x; leave it `true` on the converter or the first record finds no artifact (failure mode inferred).

> **The `unwrap` SMT above is shown as context only, not as a complete SMT config.** This
> domain owns the *converter*; the **streaming** domain owns the SMT. A pipeline that
> unwraps with only `transforms.unwrap.type` loses its lineage and watermark columns and
> silently drops deletes — `add.fields`, `delete.handling.mode` and `drop.tombstones` all
> matter. See [cdc-patterns](../../streaming/patterns/cdc-patterns.md) for the full SMT
> configuration before copying this block.

```yaml
# =============================================
# 2. Activating the bundled converter (Debezium 3.x image)
# =============================================
environment:
  ENABLE_APICURIO_CONVERTERS: "true"   # or just APICURIO_REGISTRY=<url>, which auto-enables
```

The `CONNECT_*_APICURIO_REGISTRY_AUTO-REGISTER` env-var spelling (literal hyphen) is taken from Debezium's doc, which has a typo nearby, and was not run. Prefer the JSON connector config.

```json
// =============================================
// 3. Optional: pin the wire format explicitly (no-op on 3.x)
// =============================================
"value.converter.apicurio.registry.headers.enabled": "false",
"value.converter.apicurio.registry.use-id": "contentId",
"value.converter.apicurio.registry.id-handler": "io.apicurio.registry.serde.Default4ByteIdHandler"
```

```json
// =============================================
// 4. Apicurio 2.x only (mandatory there, dead on 3.x)
// =============================================
"value.converter.apicurio.registry.url": "http://apicurio:8080/apis/registry/v2",
"value.converter.apicurio.registry.as-confluent": "true",
"value.converter.apicurio.registry.headers.enabled": "false",
"value.converter.apicurio.registry.use-id": "contentId"
```

## Debezium Documentation Defects

Verified in `documentation/modules/ROOT/pages/configuration/avro.adoc`; do not copy its Apicurio block:

- Writes `apicurio.use-id`; the real property is `apicurio.registry.use-id` (2.6.x and main).
- Mangled quoting (`key.converter.schemas.enable": "false"`), not copy-pasteable.
- Self-contradictory `use-id` value (`contentId` in example, "true (or globalId)" in prose).
- Teaches the 2.x `as-confluent` recipe while its images bundle the 3.x converter.
- Dead 1.x-era `apicurio.registry.global-id` strategy in the `KafkaConnector` example.
- Env-var typo `CONNECT_KEY_CONVERTER_APICURIO.REGISTRY_URL`.
- `schemas.enable=false` is a JSON-converter concern, inert for Avro.

Accurate: "you need to provide `apicurio.registry.url`".

## Alternative: Confluent Converter against ccompat

Viable: `io.confluent.connect.avro.AvroConverter` with `schema.registry.url=http://apicurio:8080/apis/ccompat/v7`. Not bundled (Debezium 2.0+); about 24 JARs from `packages.confluent.io`, not Maven Central. Not recommended: more work, same bytes as the bundled Apicurio converter. See [flink-avro-confluent](flink-avro-confluent.md) for licences.

## Quick Reference

| Item | Value |
|------|-------|
| Converter FQCN | `io.apicurio.registry.utils.converter.AvroConverter` |
| JSON sibling | `ExtJsonConverter` |
| Installable (if not bundled) | `apicurio-registry-distro-connect-converter` tar.gz on Maven Central |
| Bundled version | 3.2.5 (Debezium 3.7, 3.8) |

Registry 3.3.6 with a 3.2.5 bundled converter: compatibility not separately verified (same 3.x line).

## Related

- [../concepts/confluent-compatibility](../concepts/confluent-compatibility.md)
- [flink-avro-confluent](flink-avro-confluent.md)
- [../../streaming/patterns/cdc-patterns.md](../../streaming/patterns/cdc-patterns.md)
