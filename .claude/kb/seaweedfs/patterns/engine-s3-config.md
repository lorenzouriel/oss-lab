# Engine S3 Configuration for SeaweedFS

> **Purpose**: Trino, Flink/Iceberg, PyIceberg, DuckDB and Nessie-server S3 settings against a path-style SeaweedFS endpoint
> **Confidence**: 0.88
> **MCP Validated**: 2026-12-04

## Overview

Endpoint `http://seaweedfs:8333` in-network (`http://127.0.0.1:8333` from the host), bucket `lakehouse`, identity `lakehouse`, region `us-east-1` (arbitrary, never validated), **path-style required**, no TLS. Confidence is 0.88 because: the Flink recipe was assembled from verified property names and **not executed**; Iceberg's `s3.*` names were verified from Java source constants at `apache-iceberg-1.12.0`, not from docs; Trino does not compatibility-test SeaweedFS (only AWS S3 and MinIO); Nessie's `warehouses.<name>.location` format and env-var spelling remain unverifiable (below). Most settings are engine-side and identical to [the MinIO predecessor](../../minio/patterns/engine-s3-config.md).

## The Pattern

```properties
# ============================================================
# Trino 484: etc/catalog/iceberg.properties
# ============================================================
connector.name=iceberg
iceberg.catalog.type=rest
iceberg.rest-catalog.uri=http://nessie:19120/iceberg/main
iceberg.rest-catalog.warehouse=warehouse

fs.s3.enabled=true            # REQUIRED: defaults to false
s3.endpoint=http://seaweedfs:8333
s3.region=us-east-1
s3.path-style-access=true
s3.aws-access-key=lakehouse
s3.aws-secret-key=lakehouse-secret-change-me
# Only if writes fail where `aws s3 cp` works (both unverified need):
# s3.expect-continue-enabled=false
# s3.chunked-encoding-enabled=false
```

```sql
-- ============================================================
-- Flink 2.3 + iceberg-flink-runtime-2.3-1.12.0 (io-impl=S3FileIO)
-- jars in $FLINK_HOME/lib: iceberg-flink-runtime-2.3-1.12.0.jar
--                          iceberg-aws-bundle-1.12.0.jar  (else ClassNotFoundException)
-- ============================================================
CREATE CATALOG lakehouse WITH (
  'type'                 = 'iceberg',
  'catalog-type'         = 'rest',
  'uri'                  = 'http://nessie:19120/iceberg/main',
  'warehouse'            = 's3://lakehouse/warehouse',
  'io-impl'              = 'org.apache.iceberg.aws.s3.S3FileIO',
  's3.endpoint'          = 'http://seaweedfs:8333',
  's3.path-style-access' = 'true',   -- default is false
  's3.access-key-id'     = 'lakehouse',
  's3.secret-access-key' = 'lakehouse-secret-change-me',
  'client.region'        = 'us-east-1'
);
```

```yaml
# ============================================================
# pyiceberg: ~/.pyiceberg.yaml
# ============================================================
catalog:
  lakehouse:
    type: rest
    uri: http://127.0.0.1:19120/iceberg/main
    warehouse: warehouse
    s3.endpoint: http://127.0.0.1:8333      # alone => path-style
    s3.access-key-id: lakehouse
    s3.secret-access-key: lakehouse-secret-change-me
    s3.region: us-east-1
    s3.force-virtual-addressing: false      # set explicitly; NO s3.path-style-access exists
```

```sql
-- ============================================================
-- DuckDB: S3 secret (ENDPOINT is host:port, NO scheme)
-- ============================================================
INSTALL httpfs; LOAD httpfs;
INSTALL iceberg; LOAD iceberg;
CREATE OR REPLACE SECRET seaweedfs_storage (
    TYPE s3,
    KEY_ID 'lakehouse',
    SECRET 'lakehouse-secret-change-me',
    ENDPOINT '127.0.0.1:8333',   -- NOT 'http://127.0.0.1:8333'; USE_SSL picks the scheme
    URL_STYLE 'path',            -- default is vhost
    USE_SSL false
);
-- REGION may be omitted (DuckDB's SeaweedFS guide: "does not require a region").
```

```properties
# ============================================================
# Nessie 0.110.1 server (docs: projectnessie.org/nessie-0-110-1/configuration/)
# Put in a mounted application.properties
# ============================================================
nessie.catalog.default-warehouse=warehouse
nessie.catalog.warehouses.warehouse.location=<object-store-URI>   # format UNVERIFIED
nessie.catalog.service.s3.default-options.endpoint=http://seaweedfs:8333
nessie.catalog.service.s3.default-options.path-style-access=true  # unset default depends on cloud
nessie.catalog.service.s3.default-options.auth-type=STATIC
# access-key holds a SECRET NAME (a URN), not the key itself:
nessie.catalog.service.s3.default-options.access-key=urn:nessie-secret:quarkus:my-secrets.s3-default
my-secrets.s3-default.name=lakehouse                      # the access key ID
my-secrets.s3-default.secret=lakehouse-secret-change-me   # the secret access key
# region is "required for AWS" only; optional here (SeaweedFS never validates it)
# Recommended: fail at boot if a referenced secret cannot be resolved
nessie.catalog.validate-secrets=true
```

## Nessie S3 Credentials (resolved)

`...default-options.access-key` does **not** hold the access key. Docs: *"Name of the basic-credentials secret containing the access-key-id and secret-access-key"*, required when `auth-type` is `STATIC` (the default). Docs: *"Basic credentials are composites of a `name` attribute and a `secret` attribute... the `name` represents the access key ID and the `secret` represents the secret access key."* So the secret is defined by two ordinary Quarkus keys (`<prefix>.name`, `<prefix>.secret`) and referenced by URN.

- **URN grammar:** `urn:nessie-secret:<provider>:<secret-name>`. `<provider>` is **fixed** (`quarkus`, `vault`, `amazon`, `google`, `azure`); only the part after `quarkus:` (here `my-secrets.s3-default`) is user-chosen. Built-in Quarkus secrets need no `nessie.secrets.type`.
- `validate-secrets` (default `false`) validates at startup that referenced secrets resolve. Setting it `true` turns a silent mis-wire into a boot failure; this pairs with the open-endpoint footgun in [deployment-and-identity](deployment-and-identity.md).
- `path-style-access`: *"If unspecified, the default will depend on the cloud provider"*, so set it explicitly.
- Other properties seen, not needed for static credentials: `sts-endpoint` (must be set for private clouds if S3 sessions are used); `server-iam.enabled` / `client-iam.enabled` (assume-role, disabled by default).
- Per-bucket overrides live under `nessie.catalog.service.s3.buckets.<key>.` with the same suffixes. Do not copy the `endpoint=s3a://bucket1` per-bucket line in Nessie's `main`-branch `application.properties`; it contradicts the `http://` form.

**Still UNVERIFIABLE (not filled in):**
1. The format of `warehouses.<name>.location` (docs show only `<object-store-URI>`).
2. Environment-variable spelling: docs say only "(or environment variable name)" with no example. Use a mounted `application.properties`.

## DuckDB Integration Evidence

DuckDB documents SeaweedFS in two places: a **dedicated SeaweedFS section** in `duckdb.org/docs/2.0/core_extensions/iceberg/catalogs` (alongside S3 Tables, Glue, Polaris, Lakekeeper, BigLake) and a full guide page. The catalogs page states reads **and writes** work, including `CREATE TABLE`, `INSERT`, `DROP TABLE`. Caveats: that example uses SeaweedFS's **built-in** catalog on 8181, not Nessie, so only the S3 half transfers; and SeaweedFS is **absent from the page's formal supported-storage list**. A DuckDB-to-Nessie `ATTACH` snippet was assembled by the researcher and is unverified, so it is omitted.

## Engine Notes

- **Trino:** `fs.s3.enabled` is correct and defaults to `false`. Version attribution, as an observation about published docs only: the 458 docs and a Feb 2025 blog show `fs.native-s3.enabled`, the 484 docs show `fs.s3.enabled`; the sibling MinIO file's docs comparison places first appearance at 481. **No release note cites the rename**, so do not claim it as a release fact.
- **Flink:** `s3.path-style-access` default is `false`; `client.region` exists because the AWS SDK v2 needs some region.
- **pyiceberg:** `s3.path-style-access` is silently ignored; the knob is `s3.force-virtual-addressing` (docs show an example `False`, not a stated S3 default).

## Quick Reference

| Engine | Path-style | Region | Gotcha |
|--------|-----------|--------|--------|
| Trino | `s3.path-style-access=true` | `s3.region` | `fs.s3.enabled=true` required |
| Iceberg S3FileIO | `s3.path-style-access=true` | `client.region` | needs `iceberg-aws-bundle` |
| pyiceberg | implied by `s3.endpoint` | `s3.region` | no path-style property |
| DuckDB | `URL_STYLE 'path'` | optional | endpoint has no scheme |
| Nessie server | `...default-options.path-style-access` | optional | `access-key` is a secret URN; define `<prefix>.name`/`.secret` |

## Common Mistakes

### Wrong

```sql
ENDPOINT 'http://127.0.0.1:8333'      -- DuckDB: scheme not allowed
```
```yaml
s3.path-style-access: true            # pyiceberg: ignored
```

### Correct

```sql
ENDPOINT '127.0.0.1:8333'
```
```yaml
s3.endpoint: http://127.0.0.1:8333    # path-style implied
```

## Related

- [s3-compatibility](../concepts/s3-compatibility.md)
- [deployment-and-identity](deployment-and-identity.md)
- [catalog-configuration](../../trino/patterns/catalog-configuration.md)
- [client-configuration](../../nessie/patterns/client-configuration.md)
- [iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
