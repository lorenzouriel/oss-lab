# Nessie Client Configuration

> **Purpose**: Per-engine config for Flink, Trino, pyiceberg, Spark against Nessie; version floors; stale-doc warnings
> **Confidence**: 0.85
> **MCP Validated**: 2026-12-03

## Overview

Per-engine client setup for the lab's three clients: Flink 2.3 (native `catalog-impl`), Trino (`catalog.type=rest`), pyiceberg (`type=rest`). Snippets marked *synthesised* were assembled from verified property names, not quoted from one doc. Endpoint shape: [iceberg-rest-compat](../concepts/iceberg-rest-compat.md).

**Versions:** Nessie 0.110.1; Iceberg 1.12.0 (bundles Nessie client **0.108.8**, older than the server, which is fine per the notes); pyiceberg 0.12.0; Trino 484 current (Nessie recommends **443+**). Flink modules in Iceberg 1.12.0: 1.20, 2.1, 2.2, 2.3 -- but only **1.20, 2.2, 2.3 are "Maintained"**; **2.0 and 2.1 are End of Life** (capped at Iceberg 1.11.0). Target **Flink 2.3 + Iceberg 1.12.0** (`iceberg-flink-runtime-2.3-1.12.0.jar`).

## The Pattern

```sql
-- ============================================================
-- Flink 2.3: native NessieCatalog (synthesised; S3-compatible store placeholder)
-- ============================================================
-- catalog-type='nessie' is INVALID in Flink: FlinkCatalogFactory accepts only
-- hive|hadoop|rest and throws "Unknown catalog-type: ... (Must be 'hive', 'hadoop' or 'rest')".
-- Iceberg's own Flink docs list nessie/glue/jdbc -- the docs contradict the code. Code wins.
-- catalog-impl and catalog-type are mutually exclusive.
CREATE CATALOG nessie WITH (
  'type' = 'iceberg',
  'catalog-impl' = 'org.apache.iceberg.nessie.NessieCatalog',
  'uri' = 'http://nessie:19120/api/v2',          -- API version inferred from trailing /v1|/v2
  'ref' = 'main',
  'warehouse' = 's3://warehouse',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO', -- default is HadoopFileIO -> S3A path, fails w/o hadoop-aws
  's3.endpoint' = 'http://seaweedfs:8333',        -- placeholder endpoint; SeaweedFS itself not verified in notes
  's3.path-style-access' = 'true',
  's3.access-key-id' = '<key>',
  's3.secret-access-key' = '<secret>',
  'client.region' = 'us-east-1'
);
```

```text
Flink classpath:
  iceberg-flink-runtime-2.3-1.12.0.jar   (bundles iceberg-nessie; no separate nessie jar)
  iceberg-aws-bundle-1.12.0.jar          (REQUIRED: runtime jar does NOT bundle the AWS SDK)
flink-s3-fs-hadoop: NOT needed -- Flink S3 plugins serve checkpoints/HA, not Iceberg table I/O.
If URI doesn't end in /v1|/v2: set nessie.client-api-version (1 or 2).
```

```sql
-- Flink over type=rest (spec-consistent; UNVERIFIABLE as a documented/tested combination)
CREATE CATALOG nessie_rest WITH (
  'type' = 'iceberg',
  'catalog-type' = 'rest',
  'uri' = 'http://nessie:19120/iceberg/main'
);
-- iceberg-aws-bundle still needed. Do not design on this without testing it.
```

```properties
# ============================================================
# Trino: type=rest (lab choice, for dbt). Verbatim shape from Nessie's generated page.
# ============================================================
connector.name=iceberg
fs.native-s3.enabled=true
iceberg.catalog.type=rest
iceberg.rest-catalog.uri=http://nessie:19120/iceberg/main     # branch in URI (synthesised); Nessie's page uses uri=.../iceberg/ + prefix=main
iceberg.rest-catalog.vended-credentials-enabled=true          # REQUIRED: Trino cannot do S3 request signing
s3.endpoint=http://seaweedfs:8333
s3.path-style-access=true
s3.region=us-east-1
# No OAuth endpoint config in Trino -> iceberg.rest-catalog.oauth2.token=<token>
# Ports 33405/37029 on nessie-latest/trino/ are test-harness placeholders, NOT defaults.
```

```properties
# Trino: type=nessie (native; verbatim from Nessie docs). NO view or materialized view support.
connector.name=iceberg
iceberg.catalog.type=nessie
iceberg.nessie-catalog.uri=http://nessie:19120/api/v2
iceberg.nessie-catalog.ref=main
iceberg.nessie-catalog.default-warehouse-dir=s3://warehouse
fs.native-s3.enabled=true
```

```yaml
# ============================================================
# pyiceberg 0.12.0: type=rest, branch in URI (synthesised)
# ============================================================
catalog:
  nessie:
    type: rest
    uri: http://nessie:19120/iceberg/main     # NOT the prefix property
    # s3.endpoint alone already gives path-style; NO s3.path-style-access in pyiceberg
    # s3.force-virtual-addressing is the (opposite) switch
    # Only if falling back to request signing:
    # py-io-impl: pyiceberg.io.fsspec.FsspecFileIO    # + pip install "pyiceberg[s3fs]"
```

```properties
# ============================================================
# Spark (for completeness): type=rest, from Nessie's try-nessie walkthrough
# ============================================================
spark.sql.catalog.nessie=org.apache.iceberg.spark.SparkCatalog
spark.sql.catalog.nessie.type=rest
spark.sql.catalog.nessie.uri=http://127.0.0.1:19120/iceberg/main/
# Iceberg 1.12.0 pairing: iceberg-spark-runtime-4.1_2.13:1.12.0 +
#   nessie-spark-extensions-4.1_2.13:0.108.8 (match the Nessie version bundled in Iceberg)
# spark.sql.extensions = IcebergSparkSessionExtensions then NessieSparkSessionExtensions
```

## pyiceberg: five silent-failure caveats

1. **Branch-in-URI, not `prefix`** (Nessie docs: `prefix` "doesn't work for pyiceberg").
2. **Nessie version floors:** >=0.101.1 (first-commit conflict detection, #10062) and >=0.105.3 (`update_schema().add_column()`, #11397). **0.110.1 clears both.**
3. **Credential vending is OFF by default** (`server-iam.enabled` / `client-iam.enabled`, plus `sts-endpoint` for non-AWS). pyiceberg sends `X-Iceberg-Access-Delegation: vended-credentials` by default. Request-signing fallback works **only** with `py-io-impl=pyiceberg.io.fsspec.FsspecFileIO` + `s3fs`; `PyArrowFileIO` has **no signer code**, yet pyiceberg prefers PyArrow for `s3`.
4. **No `s3.path-style-access`** in pyiceberg; it is `s3.force-virtual-addressing`.
5. **Client-side `warehouse` override is reported not to take effect** (iceberg-python#2339); server config wins.

Known open wart: Nessie's `loadTable` response also carries `py-io-impl`, overriding the client's FileIO choice (nessie#10363, no fix at time of reading).

## Stale or misleading docs

| Source | Problem |
|--------|---------|
| projectnessie.org/iceberg/flink/ | Stale: `api/v1`, `iceberg-flink-runtime-1.12.0` (= Flink 1.12), no REST variant, no S3 guidance |
| Context7 `/projectnessie/nessie` | Mirrors that stale content -- **not independent corroboration** |
| iceberg.apache.org Flink docs | Lists `catalog-type` values the factory rejects |
| Nessie `prefix` guidance | Self-contradictory across pages (see iceberg-rest-compat) |

## Quick Reference

| Engine | Catalog route | Must-have extras |
|--------|---------------|------------------|
| Flink 2.3 | `catalog-impl=...NessieCatalog` | `io-impl=S3FileIO`, `iceberg-aws-bundle` |
| Trino | `iceberg.catalog.type=rest` | vended credentials; token via `oauth2.token`; Trino 443+ |
| pyiceberg | `type: rest`, `uri=.../iceberg/<branch>` | vending on, or fsspec + s3fs |
| Spark | `type=rest` | extensions artifact `0.108.8` for Iceberg 1.12.0 |

Trino: **materialized views unavailable on both** catalog types; `type=nessie` has no views at all. Views over `rest` are inferred to be better (Nessie advertises view endpoints) -- inference, not tested.

## Related

- [iceberg-rest-compat](../concepts/iceberg-rest-compat.md)
- [branching-wap](branching-wap.md)
- [nessie-architecture](../concepts/nessie-architecture.md)
- [catalog-wars (comparison)](../../lakehouse/concepts/catalog-wars.md)
