# Nessie Branching and Write-Audit-Publish

> **Purpose**: Which engines can manage Nessie branches, Spark-only SQL scope, REST-API-driven WAP, Trino/Flink/pyiceberg constraints
> **Confidence**: 0.84
> **MCP Validated**: 2026-12-03

## Overview

Nessie branches are catalog-level refs. Creating and merging them is **not engine-neutral**: the SQL (`CREATE BRANCH`, `USE REFERENCE`, `MERGE BRANCH`) is Nessie's **Spark SQL extension**. Engines such as Trino, Flink and pyiceberg can *write to* a branch but cannot manage one. For the lab, Airflow drives the branch lifecycle over Nessie's native REST API.

## Engine Scope (read first)

> **Correction to existing KB content.** `lakehouse/concepts/catalog-wars.md` (lines 32-43) and `lakehouse/patterns/catalog-setup.md` show `CREATE BRANCH ... IN nessie;`, `USE REFERENCE ... IN nessie;`, `MERGE BRANCH ... INTO main IN nessie;` with no engine qualification, while listing Nessie's engines as "Spark, Trino, Flink". That SQL is **Spark-only**. Nessie's own Trino page says verbatim: "Trino has no SQL support for managing Nessie catalog-level branches and tags. **Create them with the Nessie CLI instead.**" No Nessie SQL extensions exist for Flink (no extension module in the Nessie repo; absence of evidence, not an explicit statement). pyiceberg has no Nessie ref API. Those two `lakehouse/` files have not been edited; the discrepancy is flagged for the maintainer.

| Surface | Create/drop/assign | Merge | USE REFERENCE |
|---------|--------------------|-------|---------------|
| Spark SQL + Nessie extensions | yes | yes | yes |
| Nessie CLI / REPL | yes | yes | `USE` |
| Native REST API v2 | yes | yes | n/a |
| **Trino** | **no** | **no** | **no** |
| **Flink SQL** | **no** | **no** | **no** |
| **pyiceberg** | **no** | **no** | **no** |

The Spark extensions do **not** require the native catalog: they also work against an Iceberg `RESTCatalog` backed by Nessie (dedicated `RestCatalogBridge`; error text "The command works only when the catalog is a NessieCatalog or a RESTCatalog using the Nessie Catalog Server"). They **remain Spark-only**.

## The Pattern

```text
# ============================================================
# Lab WAP: Airflow drives branch lifecycle over native REST (paths source-verified)
# ============================================================
1. WRITE-branch   POST /api/v2/trees                         create reference (branch) off main
2. WRITE          Flink / Trino / pyiceberg write INTO that branch (see "Pointing writers")
3. AUDIT          dbt tests / quality checks read the branch
4. PUBLISH        POST /api/v2/trees/{branch}/history/merge  merge branch into main
   (or discard)   DELETE /api/v2/trees/{ref}                 drop the branch
Also available:   POST /api/v2/trees/{branch}/history/commit, .../transplant (cherry-pick),
                  PUT /api/v2/trees/{ref} (assign), GET /api/v2/trees (list)
```

```bash
# Request/response BODY shapes are NOT in the research notes. Take them from the
# running server's spec, do not guess:
curl http://nessie:19120/nessie-openapi/openapi.yaml
# Merge options (from CLI/SQL grammar): NORMAL | FORCE | DROP per behaviour or per content key; DRY = dry run.
# The HTTP field names for these were not verified.
```

```sql
-- ============================================================
-- Spark-ONLY: Nessie SQL extensions (grammar verbatim from docs)
-- ============================================================
CREATE BRANCH IF NOT EXISTS dev_feature IN nessie FROM main;
USE REFERENCE dev_feature IN nessie;
MERGE BRANCH dev_feature INTO main IN nessie;
DROP BRANCH IF EXISTS dev_feature IN nessie;
LIST REFERENCES IN nessie;   SHOW LOG IN nessie;   MERGE DRY BRANCH dev_feature INTO main IN nessie;
-- Requires NessieSparkSessionExtensions; artifact nessie-spark-extensions-*:0.108.8 for Iceberg 1.12.0.
-- Not runnable in Trino, Flink or pyiceberg.
```

## Pointing writers at a branch

```text
Flink native:   'ref' = '<branch>'                          (static in CREATE CATALOG)
Trino rest:     iceberg.rest-catalog.uri=.../iceberg/<branch>   or  prefix=<branch>
Trino nessie:   iceberg.nessie-catalog.ref=<branch>
pyiceberg:      uri: http://nessie:19120/iceberg/<branch>   (not prefix)
Commit attribution headers over REST: Nessie-Commit-Authors / -SignedOffBy / -Message
```

**Trino constraint:** a catalog's ref is static file config. A per-run branch needs either a pre-provisioned fixed branch (e.g. always `audit`, reset each run) or Trino dynamic catalogs (`CREATE CATALOG ... USING ... WITH (...)`, requires `catalog.management=dynamic`).

Trino's Iceberg connector has no branch DDL and no WAP feature of its own. A dbt-trino model cannot create or merge a Nessie branch; any design that has it do so is wrong. Something that is not Trino must own the lifecycle (REST, CLI, or Spark).

## Unverified -- do not design on

| Item | Status |
|------|--------|
| `` `table@branch` `` / `#hash` identifiers outside Spark (Flink, Trino) | UNVERIFIABLE; documented only in a Spark context |
| Iceberg `$refs` / `FOR VERSION AS OF '<branch>'` against Nessie | UNVERIFIABLE; Nessie returns one snapshot per commit, so expect no use, but no doc says so |
| Whether the web UI can create/merge refs | not documented |
| HTTP bodies for create/merge | not in notes (use OpenAPI spec) |

Spark-context identifier syntax (docs, verbatim): `` SELECT * FROM nessie.my_namespace.`my_table@my_other_branch`; `` and `#<timestamp|commit>` suffix.

## Quick Reference

| Need | Use |
|------|-----|
| Create/merge branch from Airflow | REST `POST /api/v2/trees`, `POST /api/v2/trees/{branch}/history/merge` |
| Create branch for Trino | Nessie CLI (per Nessie docs) or REST |
| Write on a branch | set ref/URI per engine (above) |
| `MERGE BRANCH` SQL | Spark only |

## Related

- [iceberg-rest-compat](../concepts/iceberg-rest-compat.md)
- [client-configuration](client-configuration.md)
- [nessie-architecture](../concepts/nessie-architecture.md)
- [catalog-wars (comparison)](../../lakehouse/concepts/catalog-wars.md)
- [catalog-setup (existing, unqualified SQL)](../../lakehouse/patterns/catalog-setup.md)
