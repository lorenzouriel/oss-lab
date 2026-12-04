---
id: S03
feature: OSS_LAKEHOUSE_LAB
title: "Stand up SeaweedFS, Nessie, Trino and the Iceberg schemas"
status: backlog
depends_on: [S02]
agent: lakehouse-architect
files: [platform/1-lakehouse/seaweedfs/bootstrap.sh, platform/1-lakehouse/seaweedfs/s3.json, platform/1-lakehouse/nessie/README.md, platform/1-lakehouse/trino/etc/catalog/iceberg.properties, platform/1-lakehouse/trino/etc/catalog/postgres.properties, platform/1-lakehouse/iceberg/bootstrap.sql, libs/osslab/src/osslab/lakehouse/catalog.py]
updated: 2026-12-04
---

## Story 3: Stand up SeaweedFS, Nessie, Trino and the Iceberg schemas (`platform/1-lakehouse/`)

**Description:** Builds the storage and catalog substrate every writer depends on: the
SeaweedFS S3 gateway, Nessie as the Iceberg REST catalog, a single-node Trino, the three
medallion schemas plus `_ingest_state`, and the one Python catalog handle that S04 and S08
reuse. Prerequisite for S04, S05, S07 and S08 — nothing can write a table until this merges.
This story carries the four ADR-012 hazards and the ADR-011 catalog-type choice.
Manifest rows 15–23, 50.

**Actual Plan**

1. Add `seaweedfs` to the `lakehouse` profile in `compose.yaml`: image
   `chrislusf/seaweedfs:4.56` — pinned, because releases are roughly weekly, and
   `ghcr.io/seaweedfs/seaweedfs` **does not exist** (401). Command, verbatim from
   `.claude/kb/seaweedfs/patterns/deployment-and-identity.md`:
   `weed server -dir=/data -volume.max=0 -master.volumeSizeLimitMB=1024 -ip=seaweedfs
   -ip.bind=0.0.0.0 -filer -s3 -s3.port=8333 -s3.config=/etc/seaweedfs/s3.json
   -s3.port.iceberg=0 -s3.port.lance=0 -metricsPort=9324`.
   All four ADR-012 hazards are handled by that line and must not be "simplified" away:
   `-dir` defaults to `os.TempDir()` (omit it and ~15 GB lands in `/tmp`); omitting
   `-s3.config` means **no authentication at all**; `-s3.port.iceberg=0` frees port 8181 from
   SeaweedFS's own built-in Iceberg catalog, which this lab does not use (Nessie does the
   branching); `-s3.port.lance=0` frees 9101. Named volume `seaweed:/data` — it must also cover
   the filer's leveldb dir (`/data/filerldb2`). Healthcheck
   `curl -fsS http://127.0.0.1:8333/healthz`.
2. Create `platform/1-lakehouse/seaweedfs/s3.json` — two identities, lowerCamelCase fields,
   `"status": "Active"`: a least-privilege `lakehouse` identity with
   `["Read:lakehouse","Write:lakehouse","List:lakehouse","Tagging:lakehouse"]`, and an
   `admin` identity with `["Admin","Read","Write","List","Tagging"]`. Never define an identity
   named `anonymous` — it grants unauthenticated callers its actions. Mount read-only at
   `/etc/seaweedfs/s3.json`. **Manifest row 116** (added in revision 1.3) — the ADR-012
   replacement for `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD`.
3. Create `platform/1-lakehouse/seaweedfs/bootstrap.sh` (row 15) — one-shot, `set -euo
   pipefail`, idempotent, `mc` is **not** used: wait for `/healthz`; create the bucket
   explicitly with `echo "s3.bucket.create -name ${LAKEHOUSE_BUCKET}" | weed shell
   -master=seaweedfs:9333` (`-autoCreateBucket` is admin-only, so the least-privilege
   identity cannot create its own bucket); then **smoke-test that auth is on** —
   `curl -s -o /dev/null -w '%{http_code}' http://seaweedfs:8333/${LAKEHOUSE_BUCKET}/`
   must not return `200`, and the script exits non-zero if it does. That check is the only
   defence against a mistyped `-s3.config` path silently yielding an open endpoint.
4. Add the **ADR-012 empirical gate** to `bootstrap.sh` as a final step, because SeaweedFS's
   conditional-write support is source-traced at tag 4.56 but was never run: PUT an object
   twice with `--if-none-match '*'` (`aws s3api put-object --if-none-match '*'`, or
   `curl -X PUT -H 'If-None-Match: *'`) and assert the **first returns 2xx and the second
   returns 412**. Fail the bootstrap loudly on anything else — Iceberg metadata commit safety
   rests on exactly this, and a silent 200 on the second PUT means lost commits under
   concurrency, not a cosmetic difference.
5. Add `nessie` to the `lakehouse` profile: `ghcr.io/projectnessie/nessie:0.110.1`
   (0.110.1 clears both pyiceberg version floors: ≥0.101.1 for first-commit conflict
   detection and ≥0.105.3 for `add_column`). Configure by **mounting an
   `application.properties` file** (**manifest row 117**), not by env vars — the Nessie env-var spelling could not be
   verified upstream, and mounting sidesteps it. Contents, grammar verbatim from
   `.claude/kb/nessie/concepts/iceberg-rest-compat.md:70-82`:
   `nessie.version.store.type=IN_MEMORY` (lab only; note in the README that restarts lose
   history), `nessie.catalog.default-warehouse=warehouse`,
   `nessie.catalog.warehouses.warehouse.location=s3://${LAKEHOUSE_BUCKET}`,
   `nessie.catalog.service.s3.default-options.region=us-east-1`,
   `nessie.catalog.service.s3.default-options.endpoint=http://seaweedfs:8333`,
   `nessie.catalog.service.s3.default-options.path-style-access=true`,
   `nessie.catalog.service.s3.default-options.access-key=urn:nessie-secret:quarkus:lakehouse-s3`,
   `lakehouse-s3.name=${S3_ACCESS_KEY}`, `lakehouse-s3.secret=${S3_SECRET_KEY}`,
   `nessie.catalog.validate-secrets=true`.
   The `access-key` property holds a **secret name, not a key** — the grammar is
   `urn:nessie-secret:<provider>:<secret-name>` where only the part after the fixed provider
   (`quarkus`) is user-chosen, and the secret is then defined by `<prefix>.name` (access key
   ID) and `<prefix>.secret`. `validate-secrets=true` makes a mis-wire fail at boot instead of
   on the first commit. The `warehouses.<name>.location` URI format is **UNVERIFIED upstream**;
   if Nessie rejects it at boot, that is the first thing to vary.
6. Create `platform/1-lakehouse/trino/etc/catalog/iceberg.properties` (row 21). Add Trino
   `484` to the `lakehouse` profile — it requires **Java 25**, so use the official
   `trinodb/trino:484` image and do not build a custom one. Properties:
   `connector.name=iceberg`, `iceberg.catalog.type=rest` (ADR-011: the `nessie` type cannot
   create views, and dbt-trino's incremental temp relations default to views),
   `iceberg.rest-catalog.uri=http://nessie:19120/iceberg`,
   `iceberg.rest-catalog.prefix=main`, `iceberg.rest-catalog.security=NONE`,
   `fs.s3.enabled=true`, `s3.endpoint=http://seaweedfs:8333`, `s3.region=us-east-1`,
   `s3.path-style-access=true`, `s3.aws-access-key=${ENV:S3_ACCESS_KEY}`,
   `s3.aws-secret-key=${ENV:S3_SECRET_KEY}`, `iceberg.file-format=PARQUET`,
   `iceberg.compression-codec=ZSTD`, and the lab-only
   `iceberg.expire-snapshots.min-retention=1h` + `iceberg.remove-orphan-files.min-retention=1h`
   (defaults are `7d`, and S08's maintenance run fails outright against them).
   **Two KB conflicts resolved here — record the resolution in the Nessie README so neither is
   re-litigated:** (a) `.claude/kb/nessie/patterns/client-configuration.md` shows
   `fs.native-s3.enabled`, but `.claude/kb/trino/patterns/catalog-configuration.md` establishes
   by comparing published doc versions that 481–484 use `fs.s3.enabled` (the old name survives
   only as a legacy alias). The Trino domain is authoritative for Trino property names →
   `fs.s3.enabled`. (b) The Nessie KB calls `iceberg.rest-catalog.vended-credentials-enabled=true`
   "REQUIRED", while also recording that credential vending is **off by default** on the
   Nessie server. Enabling it on only one side breaks. This story takes the simpler route:
   **static S3 keys on Trino, vending left off on Nessie, and the property omitted.** If
   Trino then fails S3 access, enable vending on *both* sides together, never one.
   `iceberg.file_format=PARQUET` is deliberate; do **not** add `delete_mode`/`update_mode` —
   they do not exist in Trino.
7. Create `platform/1-lakehouse/trino/etc/config.properties` (row 17:
   `coordinator=true`, `node-scheduler.include-coordinator=true`, `http-server.http.port=8080`,
   `discovery.uri=http://trino:8080`), `jvm.config` (row 18: `-Xmx4G`, `-XX:+UseG1GC`,
   `-XX:G1HeapRegionSize=32M`, `-XX:+ExitOnOutOfMemoryError` — 4 GB of the 15 GB budget),
   `node.properties` (row 19), and `log.properties` (row 20: `io.trino=INFO`).
8. Create `platform/1-lakehouse/trino/etc/catalog/postgres.properties` (row 22):
   `connector.name=postgresql`, `connection-url=jdbc:postgresql://postgres:5432/${ENV:POSTGRES_DB}`,
   `connection-user`, `connection-password` — **unprefixed** JDBC keys (MongoDB's are prefixed;
   do not mix the spellings). This catalog is what AT-006 federates against.
9. Create `platform/1-lakehouse/iceberg/bootstrap.sql` (row 23), applied by a one-shot
   `trino-init` container via `trino --execute`: `CREATE SCHEMA IF NOT EXISTS iceberg.bronze`,
   `iceberg.silver`, `iceberg.gold`, then `CREATE TABLE IF NOT EXISTS
   iceberg.bronze."_ingest_state" (pipeline varchar, source_path varchar, file_mtime bigint,
   file_size bigint, rows bigint, ingested_at timestamp(6) with time zone)` per ADR-006, with
   `WITH (format_version = 2)`. Set `format_version = 2` explicitly on every `CREATE TABLE`
   even though 2 is the default (ADR-008 — v3 is experimental in Trino 484, and an explicit
   value documents the choice).
10. Create `libs/osslab/src/osslab/lakehouse/catalog.py` (row 50): `get_catalog() ->
    pyiceberg.catalog.Catalog` using `load_catalog("nessie", **{"type": "rest", "uri":
    os.environ["NESSIE_URI"], "s3.endpoint": ..., "s3.access-key-id": ...,
    "s3.secret-access-key": ...})`. Three pyiceberg-specific traps to encode: the branch goes
    **in the URI** (`http://nessie:19120/iceberg/main`) and `prefix` does not work for
    pyiceberg; there is **no** `s3.path-style-access` property in pyiceberg (the inverse switch
    is `s3.force-virtual-addressing`, left unset); and a client-side `warehouse` override is
    reported not to take effect, so do not pass one. Add `table_identifier(namespace, table)`
    returning the `"bronze.orders"` string form used by S04's committer.
11. Create `platform/1-lakehouse/nessie/README.md` (row 16): the `rest` vs `nessie` choice and
    ADR-011's reasoning; that **materialized views are unavailable on both** catalog types, so
    Gold materializes as tables (binding on S07); that Trino cannot create or merge branches in
    SQL — Nessie's docs say verbatim *"Trino has no SQL support for managing Nessie
    catalog-level branches and tags. Create them with the Nessie CLI instead"* — and M5's WAP
    is therefore driven by Airflow against `POST /api/v2/trees` and
    `POST /api/v2/trees/{branch}/history/merge`; the two resolutions from step 6; and that
    `IN_MEMORY` version store is a lab choice that loses catalog history on restart.
12. Extend `tests/conftest.py` with an `iceberg_catalog` fixture marked `@pytest.mark.integration`
    that skips unless `NESSIE_URI` resolves, so S04's unit tests stay container-free.

**Architecture**

```text
make lakehouse
  seaweedfs:4.56  weed server -dir=/data -s3.config=s3.json -s3.port.iceberg=0
      │   :8333 S3    :9324 metrics          [hazards: /tmp, no-auth, 8181, autoCreateBucket]
      │
      ├── bootstrap.sh → bucket create → 403-on-unsigned check
      │                → If-None-Match:* PUT twice → expect 2xx then 412   [ADR-012 gate]
      │
  nessie:0.110.1  application.properties
      │   warehouse.location=s3://lakehouse   access-key=urn:nessie-secret:quarkus:lakehouse-s3
      │   :19120/iceberg  (REST)              validate-secrets=true
      │
  trino:484 (Java 25)   iceberg.properties: catalog.type=rest, prefix=main, fs.s3.enabled=true
      │                 postgres.properties: live federation  → AT-006 [S10]
      └─▶ bootstrap.sql: schemas bronze/silver/gold + bronze._ingest_state (format_version=2)

osslab.lakehouse.catalog.get_catalog()  type=rest, branch in URI  ─▶ S04 commit, S08 maintenance
```

**Acceptance Criteria**

- [ ] `make lakehouse` brings seaweedfs, nessie and trino to `healthy` in under 5 minutes
- [ ] An **unsigned** `GET http://127.0.0.1:8333/lakehouse/` is refused (not `200`), proving
      `-s3.config` loaded; `bootstrap.sh` exits non-zero if it is not
- [ ] Two consecutive `PUT`s of the same key with `If-None-Match: *` return `2xx` then
      **`412`** — the ADR-012 gating risk is now empirically closed, not just source-traced
- [ ] No SeaweedFS process listens on 8181 or 9101; `-dir` is volume-backed and `/tmp` inside
      the container stays under 100 MB after a write test
- [ ] Nessie starts with `nessie.catalog.validate-secrets=true` and does not log a secret
      resolution failure; `GET /iceberg/main/v1/config` returns 200
- [ ] `trino --execute "SHOW SCHEMAS FROM iceberg"` lists `bronze`, `silver`, `gold`
- [ ] `SELECT * FROM iceberg.bronze."_ingest_state"` returns 0 rows and
      `SHOW CREATE TABLE` reports `format_version = 2`
- [ ] `trino --execute "SELECT count(*) FROM postgres.public.orders"` returns a non-zero count
- [ ] `iceberg.properties` contains `fs.s3.enabled=true` and **no** `fs.native-s3.enabled`,
      **no** `hive.s3.*`, **no** `delete_mode`/`update_mode`, and **no**
      `vended-credentials-enabled`
- [ ] `iceberg.expire-snapshots.min-retention` and `remove-orphan-files.min-retention` are both
      `1h`, so S08's maintenance is permitted to run
- [ ] `osslab.lakehouse.catalog.get_catalog()` passes no `prefix` and no `warehouse`, and
      round-trips a `create_table`/`drop_table` against `bronze` from a Python shell
- [ ] Every new published port binds `127.0.0.1`
