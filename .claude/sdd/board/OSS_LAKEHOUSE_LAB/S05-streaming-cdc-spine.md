---
id: S05
feature: OSS_LAKEHOUSE_LAB
title: "Stream Postgres CDC into Bronze via Kafka and Flink"
status: backlog
depends_on: [S02, S03]
agent: streaming-engineer
files: [platform/3-streaming/connect/Dockerfile, platform/3-streaming/connect/register.sh, platform/3-streaming/flink/Dockerfile, platform/3-streaming/flink/conf/config.yaml, platform/3-streaming/flink/submit.sh, pipelines/cdc_postgres/connector.json, pipelines/cdc_postgres/pipeline.yml, pipelines/cdc_postgres/flink/01_sources.sql, pipelines/cdc_postgres/flink/02_bronze.sql]
updated: 2026-12-04
---

## Story 5: Stream Postgres CDC into Bronze via Kafka and Flink (`platform/3-streaming/`, `pipelines/cdc_postgres/`)

**Description:** Delivers the always-on data plane: Kafka 4.0 in KRaft mode, Apicurio 3.x as
the Avro registry, Debezium unwrapping to an insert-only topic, and Flink 2.3 appending to
Bronze — all activated by one-shot init containers, with no DAG anywhere (ADR-007).
Satisfies AT-002 and AT-013, and creates the structural fact AT-011 guards. Prerequisite for
Story 7 (`silver.scd_orders` reads `bronze.orders`) and Story 8. Manifest rows 28–37, 56, 57,
67–72.

**Actual Plan**

1. Add `kafka` to the `streaming` profile: `apache/kafka:4.0.0`, KRaft combined mode
   (`KAFKA_PROCESS_ROLES=broker,controller`, `KAFKA_NODE_ID=1`,
   `KAFKA_CONTROLLER_QUORUM_VOTERS=1@kafka:9093`) — no ZooKeeper container exists in 4.0.
   `KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1` and the same for the three internal Connect
   topics; the defaults of 3 make a single broker fail to create them. Create
   `platform/3-streaming/kafka/topics.sh` (row 29): pre-create `rcd.public.<table>` for the 16
   Postgres tables from `../rcd-corp/rcd_data/routing.py:53-71`, 3 partitions,
   `retention.ms=604800000`, `cleanup.policy=delete` — **not** `compact`: Bronze is the change
   log (ADR-001) and compaction would discard the history AT-003/AT-004 assert. Create
   `platform/3-streaming/kafka/README.md` (row 28) on KRaft and why no ZooKeeper.
2. Add `apicurio` to the `streaming` profile: `apicurio/apicurio-registry:3.3.6` — **3.x is a
   version floor, not a preference** (ADR-010). On 2.x the schema id goes into Kafka headers
   and Flink's `avro-confluent` cannot deserialize at all. Consequences of 3.x that the build
   must not "fix": one image with `APICURIO_STORAGE_KIND=sql` (not the 2.x `-mem`/`-sql`/
   `-kafkasql` trio), the UI is a **separate** container (`apicurio-registry-ui`), the env
   prefix is `APICURIO_*` and 3.x **ignores** `REGISTRY_*`, and the healthcheck is
   `:9000/health/ready` — **not** on 8080. Never set
   `apicurio.ccompat.legacy-id-mode.enabled=true`: it flips ccompat `id` to `globalId` while
   the serde writes `contentId`, breaking Flink. Create
   `platform/3-streaming/apicurio/README.md` (row 30): Apache-2.0 vs Confluent Community
   License, and the honest scope note that Flink's `avro-confluent` pulls
   `io.confluent:kafka-schema-registry-client` (Apache-2.0) so the lab cannot claim "zero
   Confluent code" — the real licence trap is the Protobuf and JSON Schema converters.
3. Create `platform/3-streaming/connect/Dockerfile` (row 31) from
   `quay.io/debezium/connect:3.8` and install **no converter JAR**: the Debezium 3.7/3.8
   Connect images already bundle Apicurio 3.2.5, so the image only sets
   `ENV ENABLE_APICURIO_CONVERTERS=true` and the registry URL. Note in a comment that the
   bundled converter (3.2.5) is a minor behind the server (3.3.6) and that this is fine —
   both are 3.x, so the wire-format defaults match. Add `/secrets` as a mount point for
   `FileConfigProvider`. Create `connect-distributed.properties` (row 32) with
   `config.providers=file`,
   `config.providers.file.class=org.apache.kafka.common.config.provider.FileConfigProvider`,
   the three internal topics at replication factor 1, and
   `errors.tolerance=all` + `errors.deadletterqueue.topic.name=errors.deadletter` per the
   DESIGN Error Handling table.
4. Create `pipelines/cdc_postgres/connector.json` (row 69) **verbatim from DESIGN Code
   Pattern 1 as corrected in revision 1.3** — `message.key.columns` and
   `publication.autocreate.mode` are now in the pattern itself. Expand `table.include.list`
   **and** `message.key.columns` to all 16 Postgres tables. Three points to get right:
   (a) `"message.key.columns": "public.products:sku;public.<t>:id;..."` — required because
   `rcd-corp/docs/sources/postgres.md:32` states *"No indexes, primary keys or foreign keys
   are created"*, so Debezium has no PK metadata and would emit **null-keyed** records. Note
   the exception: `products` is keyed on **`sku`** (`postgres.md:108`), all other 15 on `id`.
   The DEFINE's claim that `web_sessions.session_id` is "the only table in the project
   breaking that convention" is **wrong**;
   (b) `"database.password": "${file:/secrets/pg.properties:password}"` stays as written —
   no inline password ever reaches a committed `connector.json`;
   (c) `"slot.name": "rcd_slot"`, `"publication.name": "rcd_pub"`,
   `"publication.autocreate.mode": "disabled"` — S02 already created `rcd_pub FOR ALL TABLES`
   and Debezium must not try to replace it.
   Keep `drop.tombstones=true`, `delete.handling.mode=rewrite` and
   `add.fields=op,source.ts_ms,source.lsn` exactly (ADR-004); keep the registry URLs on
   `/apis/registry/v3`. **Open Question #1 default:** the table list stays **literal** here and
   duplicated in `pipeline.yml`, with S10's AT-010 test catching drift — confirm at `/define`
   before templating.
5. Create `platform/3-streaming/connect/register.sh` (row 33): one-shot `connect-init` in the
   `streaming` profile. Wait for `:8083/`, then for every `pipelines/*/connector.json` do
   `PUT /connectors/<name>/config` with the `config` sub-object — `PUT` is idempotent, so
   re-running converges instead of 409-ing (ADR-007). Exit 0 after the last PUT; liveness
   belongs to Prometheus (S08), never to a retry loop.
6. Create `platform/3-streaming/flink/Dockerfile` (row 34) from `flink:2.3-scala_2.12-java17`
   and drop exactly four jars into `/opt/flink/lib/`:
   `iceberg-flink-runtime-2.3-1.12.0.jar` (bundles `iceberg-nessie`; **no** separate Nessie
   jar is needed), `iceberg-aws-bundle-1.12.0.jar` (**required** — the runtime jar does not
   bundle the AWS SDK), `flink-sql-connector-kafka-*.jar`, and
   `flink-sql-avro-confluent-registry-2.3.0.jar`. Do **not** add `flink-s3-fs-hadoop`: Flink's
   S3 plugins serve checkpoints and HA, not Iceberg table I/O. Pin every jar with a checksum.
7. Create `platform/3-streaming/flink/conf/config.yaml` (row 35 — **renamed**). The manifest
   says `flink-conf.yaml`, but ADR-009 states that file no longer exists in Flink 2.x; the file
   is `config.yaml` with nested YAML keys. Set `execution.checkpointing.interval: 30s`,
   `state.backend: rocksdb`, `state.backend.incremental: true`, `parallelism.default: 2`,
   `execution.checkpointing.storage: filesystem` with a local volume-backed dir,
   `restart-strategy: exponential-delay`. Checkpoint interval is also the Bronze commit
   cadence. Create `conf/log4j-console.properties` (row 36).
8. Create `pipelines/cdc_postgres/flink/01_sources.sql` (row 71) from DESIGN Code Pattern 2,
   which revision 1.3 corrected to the prefixed `'value.format' = 'avro-confluent'` /
   `'value.avro-confluent.url'` spelling — the form
   `.claude/kb/apicurio/patterns/flink-avro-confluent.md` documents, and the one that composes
   if a key format is ever added. It is `avro-confluent`, **never**
   `debezium-avro-confluent` — the SMT already unwrapped the envelope, and the Debezium format
   would yield a changelog needing an upsert sink, which ADR-001 forbids. Declare the four
   unwrap-added columns as `__op STRING`, `__source_ts_ms BIGINT`, `__source_lsn BIGINT`,
   `__deleted STRING`. Prepend the Nessie catalog DDL from
   `.claude/kb/nessie/patterns/client-configuration.md`: `catalog-impl =
   'org.apache.iceberg.nessie.NessieCatalog'`, `uri = 'http://nessie:19120/api/v2'`,
   `ref = 'main'`, `warehouse = 's3://${LAKEHOUSE_BUCKET}'`,
   `io-impl = 'org.apache.iceberg.aws.s3.S3FileIO'`, `s3.endpoint`,
   `s3.path-style-access = 'true'`, `client.region = 'us-east-1'`.
   **`catalog-type = 'nessie'` is invalid and must never be written** — `FlinkCatalogFactory`
   accepts only `hive|hadoop|rest` and throws *"Unknown catalog-type"*; Iceberg's own Flink
   docs contradict its source here, and the code wins (ADR-009, confirmed independently by two
   research buckets). `io-impl` is **not** optional: NessieCatalog defaults to `HadoopFileIO`,
   which takes the S3A path and fails without `hadoop-aws`.
9. Create `pipelines/cdc_postgres/flink/02_bronze.sql` (row 72) from DESIGN Code Pattern 2:
   `INSERT INTO` each Bronze table selecting the business columns plus `_cdc_op`,
   `_cdc_ts_ms`, `_cdc_lsn`, `(__deleted = 'true') AS _cdc_deleted`, `CURRENT_TIMESTAMP AS
   _ingested_at`, `'postgres' AS _source_system`. Append only; no upsert, no MERGE.
   Start with `orders`, `customers` and `order_items` — the three tables AT-002/003/004 and
   S07's Silver models need — and leave the remaining 13 to a follow-up within this story once
   the three are green.
10. Create `platform/3-streaming/flink/submit.sh` (row 37): one-shot `flink-init`, submits every
    `pipelines/*/flink/*.sql` in lexical order through the SQL Gateway
    (`POST /v1/sessions`, then `/statements`), then exits. **Never** re-submit on failure —
    Flink's restart strategy and RocksDB checkpoint recovery handle that far better, and an
    external re-submit fights the recovery (ADR-007).
11. Create `libs/osslab/src/osslab/connect/client.py` (row 56) and
    `flink/client.py` (row 57): thin REST clients (`list_connectors`, `connector_status`,
    `put_connector_config`; `submit_sql`, `checkpoint_age_seconds`). They exist for tests and
    the init scripts only — **no DAG imports them**, which is what AT-011 and S10's structural
    test assert.
12. Create `pipelines/cdc_postgres/pipeline.yml` (row 68) with `mode: streaming`, no
    `schedule`, the 16 tables with their PKs (`products: [sku]`, the rest `[id]`), topics and
    Bronze targets. Create `pipelines/cdc_postgres/schema.yml` (row 70) transcribed from
    `../rcd-corp/docs/sources/postgres.md`. Create `pipelines/cdc_postgres/README.md`
    (row 67) — "this pipeline has no DAG, and here is why": ADR-007, init containers,
    Prometheus for liveness.

**Architecture**

```text
postgres (wal_level=logical, REPLICA IDENTITY FULL ← S02)
   │ pgoutput / slot rcd_slot / publication rcd_pub
   ▼
connect  Debezium 3.8 + bundled Apicurio 3.2.5 converter
   │   SMT ExtractNewRecordState: drop.tombstones=true, delete.handling.mode=rewrite,
   │   add.fields=op,source.ts_ms,source.lsn      message.key.columns (products:sku!)
   ▼                                        ▲
kafka 4.0 KRaft  rcd.public.<table>  ◄──────┴── apicurio 3.3.6  /apis/registry/v3
   │  cleanup.policy=delete (NOT compact)              /apis/ccompat/v7  (Flink reads here)
   │  value.format = avro-confluent   ← insert-only, NOT debezium-avro-confluent
   ▼
flink 2.3  CREATE CATALOG ... catalog-impl=NessieCatalog + io-impl=S3FileIO
   │        checkpoint 30s = Bronze commit cadence
   └─▶ INSERT INTO iceberg.bronze.<t>  (append + 5 lineage cols)   [no DAG — ADR-007]
```

**Acceptance Criteria**

- [ ] `make streaming` reaches healthy; `connect-init` and `flink-init` both **exit 0** and
      stay exited — neither restarts in a loop
- [ ] `GET /connectors/cdc-postgres/status` reports `RUNNING` with 0 failed tasks
- [ ] Re-running `register.sh` against a running connector returns 200 and changes nothing
      (idempotent `PUT`, no 409)
- [ ] An `INSERT` into `public.orders` produces a `c` event on `rcd.public.orders` and the row
      appears in `bronze.orders` within 60 s (AT-002)
- [ ] Every Kafka record carries a non-null key; `products` records are keyed on `sku`
- [ ] `bronze.orders` rows carry all five lineage columns, with `_cdc_lsn` strictly increasing
      across successive events for one `id`
- [ ] Killing and restarting the Connect container resumes from the stored offset and adds
      **no duplicate `id` values** to `bronze.orders` (AT-013)
- [ ] No `debezium-avro-confluent` string exists anywhere in `pipelines/`
- [ ] No `catalog-type` property appears in any Flink SQL file; `catalog-impl` and `io-impl`
      are both present
- [ ] `platform/3-streaming/flink/conf/` contains `config.yaml` and **no** `flink-conf.yaml`
- [ ] `apicurio.ccompat.legacy-id-mode.enabled` and `as-confluent` appear nowhere
- [ ] Zero `dag.py` files exist under `pipelines/cdc_postgres/` (AT-011)
- [ ] No connector password appears in any tracked file — only the
      `${file:/secrets/...}` indirection
- [ ] `cleanup.policy` is `delete` on every `rcd.public.*` topic
