# ClickHouse Knowledge Base

> **Purpose**: ClickHouse as the realtime serving layer — MergeTree family, Kafka engine, materialized views, Kafka ingestion, 1-minute rollups for Grafana, Iceberg drill-down
> **MCP Validated**: 2026-12-03

ClickHouse ships monthly (26.x at validation date). Every version-gated claim in this domain carries its version; anything the docs did not state is marked UNVERIFIED rather than filled in. Licence: Apache-2.0.

## Quick Navigation

### Concepts (< 150 lines each)

| File | Purpose |
|------|---------|
| [concepts/mergetree-engines.md](concepts/mergetree-engines.md) | Parts, merges, sparse index, ORDER BY, partitioning, TTL, engine variants |
| [concepts/kafka-engine.md](concepts/kafka-engine.md) | Consuming-stream semantics, settings, virtual columns, AvroConfluent, lag |
| [concepts/materialized-views.md](concepts/materialized-views.md) | Insert triggers, TO clause, POPULATE, -State/-Merge, refreshable MVs |

### Patterns (< 200 lines each)

| File | Purpose |
|------|---------|
| [patterns/kafka-ingestion.md](patterns/kafka-ingestion.md) | Kafka engine → MV → MergeTree, dead-letter MV, compose, memory caps |
| [patterns/realtime-aggregation.md](patterns/realtime-aggregation.md) | 1-minute AggregatingMergeTree rollup + Grafana read query |
| [patterns/iceberg-external.md](patterns/iceberg-external.md) | Read Iceberg via DataLakeCatalog/Nessie, version-gated flags, read-only stance |

---

## Quick Reference

- [quick-reference.md](quick-reference.md) - Numbers, settings, system tables, integrations

## Related Domains

- [Kafka fundamentals](../streaming/concepts/kafka-fundamentals.md) - topics, partitions, consumer groups
- [Apicurio](../apicurio/index.md) - schema registry (Confluent-compatible endpoint)

## Agent Usage

No ClickHouse specialist agent exists; these agents are the closest fit.

| Agent | Primary Files | Use Case |
|-------|---------------|----------|
| data-platform-engineer | patterns/kafka-ingestion.md, patterns/iceberg-external.md | Compose, memory caps, Iceberg wiring |
| streaming-engineer | concepts/kafka-engine.md, patterns/kafka-ingestion.md | Consumer config, Avro, error handling |
| sql-optimizer | concepts/mergetree-engines.md, patterns/realtime-aggregation.md | ORDER BY choice, rollup and query design |
