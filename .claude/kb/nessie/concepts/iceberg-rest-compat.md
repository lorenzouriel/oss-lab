# Nessie Iceberg REST Compatibility

> **Purpose**: REST base path, branch/warehouse selection, prefix grammar, advertised endpoints, native vs REST, credential vending
> **Confidence**: 0.88
> **MCP Validated**: 2026-12-03

## Overview

Nessie serves an Iceberg REST catalog next to its native API. The docs still label Iceberg REST support **"experimental"**; S3 is the mature path (GCS and ADLS are additionally experimental). Nessie does **not** implement the full Iceberg REST spec. Per-engine config lives in [client-configuration](../patterns/client-configuration.md).

## The Concept

### Base path and reference selection

The base path is **`/iceberg`** (no `v1`); the *client* appends `v1`.

```text
http://127.0.0.1:19120/iceberg                       default warehouse, default branch
http://127.0.0.1:19120/iceberg/my_branch             branch/tag appended to the URI
http://127.0.0.1:19120/iceberg/|pii                  named warehouse "pii" -- the | is MANDATORY
http://127.0.0.1:19120/iceberg/experiments|sales     branch "experiments" + warehouse "sales"

Wire routes (source-verified):
GET /iceberg/v1/config                 default branch
GET /iceberg/<reference>/v1/config     named branch/tag (Nessie-specific route)
    /iceberg/v1/{prefix}/namespaces/...   prefix = {ref}|{warehouse}
```

`ref` in a prefix may carry `@hash`, so a prefix can pin a commit.

### `uri` form vs `prefix` form

Nessie's docs say "Don't set `prefix`" and that it "doesn't work for pyiceberg", yet Nessie's own Trino page sets `iceberg.rest-catalog.prefix=main`. Source reading reconciles it: Nessie returns `prefix` as a config **default** and `uri` as an **override** (reset to `.../iceberg/`); a client-set `prefix` beats the default.

| Route | Mechanism | Use |
|-------|-----------|-----|
| `uri=.../iceberg/<branch>` | config fetched at `<ref>/v1/config`; server returns `prefix` default | Works for every compliant client incl. pyiceberg; **recommended** |
| `uri=.../iceberg` + client `prefix=<branch>` | client value wins | What Nessie's Trino page does |

Whether `prefix` works in pyiceberg 0.12.0 despite the docs note: **UNVERIFIABLE** (code reads a `prefix` property; not run). Use the URI form.

### Advertised endpoints (source, `main`)

- namespaces: list, load, exists, create, update, delete
- `POST /v1/{prefix}/transactions/commit` (multi-table commit)
- tables: list, load, exists, create, update (commit), delete, rename, register, load-credentials, sign (S3 request signing), report-metrics
- views: list, load, exists, create, update, delete, rename

**Not advertised:** server-side scan planning (`plan`, `fetch-scan-tasks`). `POST /v1/oauth/tokens` returns **501 Not Implemented** ("configure the catalog client with the oauth2-server-uri property").

### Native `NessieCatalog` vs REST

| Aspect | Native (`type=nessie` / `catalog-impl`) | REST (`type=rest`) |
|--------|------------------------------------------|--------------------|
| Client talks to | `/api/v1` or `/api/v2` | `/iceberg` |
| Object-store config | **Client** (`io-impl` + `s3.*`) | **Server**; client gets FileIO settings + vended creds or signing |
| Default FileIO | `HadoopFileIO` (set `io-impl` for S3) | server-provided |
| Status in docs | no deprecation notice found | labelled "experimental" |

Both can run side by side. The docs state **no recommendation** and **no deprecation notice for `NessieCatalog`**; the newest pages are written only for `type=rest` and the migration table points nessie to rest, but that is not asserted as an opinion.

### REST-mode behaviours

- Only **one Iceberg snapshot per Nessie commit** is returned (deliberate, for cross-branch isolation). Time travel uses Nessie refs/commits/timestamps, not Iceberg snapshot history.
- Table base locations are **mandated by Nessie**; client changes to base location are ignored.
- Commit attribution headers: `Nessie-Commit-Authors`, `Nessie-Commit-SignedOffBy`, `Nessie-Commit-Message`.

### Server-side object store config (required before any client works)

```properties
nessie.catalog.default-warehouse=warehouse
nessie.catalog.warehouses.warehouse.location=s3://my-bucket
nessie.catalog.service.s3.default-options.region=us-west-2
nessie.catalog.service.s3.default-options.access-key=urn:nessie-secret:quarkus:my-secrets.s3-default
# grammar: urn:nessie-secret:<provider>:<secret-name>. <provider> is fixed
# (quarkus|vault|amazon|google|azure); the key prefix after it is user-chosen.
my-secrets.s3-default.name=awsAccessKeyId      # = access key ID
my-secrets.s3-default.secret=awsSecretAccessKey # = secret access key
# non-AWS S3:
nessie.catalog.service.s3.default-options.endpoint=http://localhost:9000
nessie.catalog.service.s3.default-options.path-style-access=true
```

Quoted from the docs (MinIO-style example). Applying it to SeaweedFS is by analogy: the notes cover "S3-compatible" generally, **SeaweedFS specifically is not verified**.

### Credential vending vs request signing

| | Vended credentials | Request signing |
|-|--------------------|-----------------|
| Default | **OFF** | **ON** (`request-signing-enabled`) |
| Enable | `...s3.default-options.server-iam.enabled` and `client-iam.enabled` | -- |
| Non-AWS | `...default-options.sts-endpoint` **must** be set | -- |
| Cost | Nessie calls it "faster and less resource intensive" | a Nessie REST call per S3 request |
| Negotiation | `X-Iceberg-Access-Delegation: vended-credentials` | `remote-signing` |

Which Nessie version introduced vending: **UNVERIFIABLE**. Whether STS-based vending works against SeaweedFS: **not covered by the notes** (docs mention STS for AWS, GCP and "some alternative S3 implementations like Minio").

## Quick Reference

| Question | Answer |
|----------|--------|
| REST base URI | `http://host:19120/iceberg` |
| Pick branch | append to URI (`/iceberg/<branch>`) |
| Pick warehouse | `/iceberg/<ref>\|<warehouse>`, pipe mandatory |
| OAuth token endpoint | 501; use client-side token config |
| Scan planning | not advertised |

## Common Mistakes

### Wrong

```text
uri=http://nessie:19120/iceberg/v1        (client already appends v1)
uri=http://nessie:19120/iceberg/sales     (meant warehouse "sales"; this selects branch "sales")
```

### Correct

```text
uri=http://nessie:19120/iceberg/main
uri=http://nessie:19120/iceberg/|sales    (default branch, warehouse "sales")
```

## Related

- [nessie-architecture](nessie-architecture.md)
- [client-configuration](../patterns/client-configuration.md)
- [catalog-wars (comparison)](../../lakehouse/concepts/catalog-wars.md)
- [iceberg-v3 (format spec)](../../lakehouse/concepts/iceberg-v3.md)
