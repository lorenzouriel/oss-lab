# Engine S3 Configuration for MinIO

> **Purpose**: Trino, Flink/Iceberg, PyIceberg, DuckDB and Nessie-server S3 settings against a path-style MinIO endpoint
> **Confidence**: 0.85
> **MCP Validated**: 2026-12-03

## Overview

Endpoint `http://minio:9000`, path-style, plain HTTP, user `iceberg`. Versions verified: Trino 484 docs, Iceberg 1.12.0 with Flink 2.3, PyIceberg 0.12.0, DuckDB 2.0 LTS, Nessie 0.110.1. Confidence is 0.85: the Flink recipe was assembled from three verified sources and **not executed**, and **Iceberg's `s3.*` property names are absent from every version of Iceberg's AWS docs page**, so they were verified only from Java source constants. **No docs-only citation exists** for them. Most settings are engine-side and apply to any S3-compatible store (this lab's store is [seaweedfs](../../seaweedfs/index.md)).

## The Pattern

```properties
# ============================================================
# Trino: etc/catalog/iceberg.properties (Trino 484 docs)
# ============================================================
connector.name=iceberg
iceberg.catalog.type=nessie
iceberg.nessie-catalog.uri=http://nessie:19120/api/v2
iceberg.nessie-catalog.ref=main
iceberg.nessie-catalog.default-warehouse-dir=s3://warehouse   # s3:// form is inference; docs show /tmp

fs.s3.enabled=true      # REQUIRED: defaults to false. Was fs.native-s3.enabled
s3.endpoint=http://minio:9000   # URL including scheme
s3.region=us-east-1             # convention; not marked required
s3.path-style-access=true
s3.aws-access-key=iceberg
s3.aws-secret-key=iceberg-secret-change-me
# Only if the store rejects them (both default true):
# s3.expect-continue-enabled=false
# s3.chunked-encoding-enabled=false
```

```sql
-- ============================================================
-- Flink 2.3 + Iceberg 1.12.0: Nessie native API, client-side S3
-- jars: iceberg-flink-runtime-2.3-1.12.0.jar + iceberg-aws-bundle-1.12.0.jar
-- ============================================================
CREATE CATALOG nessie_catalog WITH (
  'type'                 = 'iceberg',
  'catalog-impl'         = 'org.apache.iceberg.nessie.NessieCatalog',  -- NOT 'catalog-type'='nessie'
  'uri'                  = 'http://nessie:19120/api/v2',
  'ref'                  = 'main',
  'warehouse'            = 's3://warehouse',
  'io-impl'              = 'org.apache.iceberg.aws.s3.S3FileIO',       -- always set
  's3.endpoint'          = 'http://minio:9000',
  's3.path-style-access' = 'true',
  's3.access-key-id'     = 'iceberg',
  's3.secret-access-key' = 'iceberg-secret-change-me',
  'client.region'        = 'us-east-1'
);
-- Via Nessie's Iceberg REST endpoint, S3 settings live server-side:
--   'catalog-type'='rest', 'uri'='http://nessie:19120/iceberg'
```

```yaml
# ============================================================
# PyIceberg 0.12.0: ~/.pyiceberg.yaml (client-side S3 fallback)
# ============================================================
catalog:
  nessie:
    type: rest
    uri: http://nessie:19120/iceberg      # /iceberg, not /api/v2
    py-io-impl: pyiceberg.io.pyarrow.PyArrowFileIO
    s3.endpoint: http://minio:9000        # alone => path-style
    s3.access-key-id: iceberg
    s3.secret-access-key: iceberg-secret-change-me
    s3.region: us-east-1
    # NO s3.path-style-access exists; inverse knob is s3.force-virtual-addressing
```

```sql
-- ============================================================
-- DuckDB 2.0 LTS: CREATE SECRET (preferred)
-- ============================================================
CREATE OR REPLACE SECRET minio_secret (
    TYPE s3, PROVIDER config,
    KEY_ID 'iceberg', SECRET 'iceberg-secret-change-me',
    ENDPOINT 'minio:9000',    -- scheme-less; USE_SSL picks http/https
    URL_STYLE 'path',         -- default is vhost
    USE_SSL false,
    REGION 'us-east-1',
    SCOPE 's3://warehouse'
);
-- Legacy (docs: "avoid using these methods"; NOT labelled deprecated):
-- SET s3_endpoint='minio:9000'; SET s3_url_style='path'; SET s3_use_ssl=false; ...
```

```yaml
# ============================================================
# Nessie 0.110.1 server: S3 defaults (dotted names as env entries)
# ============================================================
- nessie.catalog.default-warehouse=warehouse
- nessie.catalog.warehouses.warehouse.location=s3://warehouse/
- nessie.catalog.service.s3.default-options.endpoint=http://minio:9000/
- nessie.catalog.service.s3.default-options.path-style-access=true
- nessie.catalog.service.s3.default-options.region=us-east-1
- nessie.catalog.service.s3.default-options.auth-type=STATIC
- nessie.catalog.service.s3.default-options.access-key=urn:nessie-secret:quarkus:nessie.catalog.secrets.access-key
- nessie.catalog.secrets.access-key.name=iceberg          # key prefix is user-chosen;
-                                                        # the 'quarkus' provider token is NOT
- nessie.catalog.secrets.access-key.secret=iceberg-secret-change-me
```

## Facts by Engine

**Trino** `[P-DOC]`/`[P-CODE]`
- `fs.s3.enabled` replaced `fs.native-s3.enabled` (PR trinodb/trino#29070, merged 2026-04-11); the old name survives only as a `@LegacyConfig` alias. **On the release attribution:** no release note from 480-484 cites the PR, but comparing the published docs shows `fs.native-s3.enabled` in 460/470/475/480 and `fs.s3.enabled` in 481-484 — so 481 is where the new name first appears in the docs. Treat that as an observation about the documentation, not a changelog citation. Every blog recipe online still shows the old name.
- "Native S3 is the default now" is **false**: it defaults to `false`.
- Legacy `hive.s3.*` is **removed** (release 481 notes), not just deprecated.
- Consistent with [catalog-configuration](../../trino/patterns/catalog-configuration.md).

**Flink / Iceberg** `[P-DOC]`/`[P-CODE]`
- With `S3FileIO`, only `iceberg-aws-bundle` is needed; **`flink-s3-fs-hadoop` is NOT needed** (Flink's plugins serve checkpoints/HA, not Iceberg table I/O, and use a different key namespace `s3.access-key`). Iceberg: *"S3FileIO is recommended... rather than the S3A FileSystem."*
- **Omitting `io-impl` is unsafe**: `NessieCatalog` defaults to `HadoopFileIO`, silently taking the S3A path and failing without `hadoop-aws`.
- Flink 2.0 and 2.1 are **EOL** for Iceberg; pin Flink 2.3 (or 2.2) with `iceberg-flink-runtime-2.3-1.12.0.jar`.
- `flink-conf.yaml` no longer exists in Flink 2.x; it is `config.yaml`. No documented way to declare Iceberg catalog `WITH` properties there; use `-i init.sql`.
- Flink's factory rejects `catalog-type=nessie` (accepts hive, hadoop, rest) even though its docs list it.
- Whether `client.region` is required is unstated; source applies it only when set.

**PyIceberg**: `PyArrowFileIO` is tried first; use `FsspecFileIO` only for Nessie request signing or SSE-KMS. Setting `prefix` does not work for pyiceberg with Nessie.

**DuckDB**: `iceberg` is a **core** extension and **supports writes** with a catalog attached (merge-on-read, positional deletes only). `httpfs` autoloads. Nessie has no DuckDB doc page; attach it as a generic REST catalog (in the extension's CI matrix).

**Nessie**: `nessie.catalog.secrets.*` as a literal schema is **refuted** (0 hits); it is URN indirection. Grammar is `urn:nessie-secret:<provider>:<secret-name>`, where `<provider>` is **fixed** (`quarkus`, `vault`, `amazon`, `google`, `azure`) and only the Quarkus key prefix after `quarkus:` is user-chosen. Set `nessie.catalog.validate-secrets=true` (default `false`) to fail at boot rather than silently on first commit. Iceberg REST support in Nessie is documented as experimental. See [client-configuration](../../nessie/patterns/client-configuration.md).

## Quick Reference

| Engine | Path-style | Region | Gotcha |
|--------|-----------|--------|--------|
| Trino | `s3.path-style-access=true` | `s3.region` | `fs.s3.enabled=true` required |
| Iceberg S3FileIO | `s3.path-style-access=true` | `client.region` | set `io-impl` |
| PyIceberg | implied by `s3.endpoint` | `s3.region` | no path-style property |
| DuckDB | `URL_STYLE 'path'` | `REGION` | endpoint scheme-less |
| Nessie server | `...default-options.path-style-access` | `...default-options.region` | `access-key` is a secret reference |

## Common Mistakes

### Wrong

```properties
fs.native-s3.enabled=true     # old name, alias only
s3.path-style-access=true     # in pyiceberg: no such property
```

### Correct

```properties
fs.s3.enabled=true
```

## Related

- [s3-compatibility](../concepts/s3-compatibility.md)
- [catalog-configuration](../../trino/patterns/catalog-configuration.md)
- [client-configuration](../../nessie/patterns/client-configuration.md)
- [iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
