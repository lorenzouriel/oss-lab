# Trino Federation

> **Purpose**: Live reads over PostgreSQL, SQL Server, MongoDB - pushdown asymmetry, the same-catalog join rule, string predicates, query() escape hatch
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

Each source is a catalog, and one SQL statement can span catalogs. Capability is unequal: PostgreSQL and SQL Server have documented join/limit/Top-N/aggregate pushdown; MongoDB documents none. The governing limit: for a join to be pushed down, "the tables in the join must be from the same catalog".

## The Governing Rule

From the pushdown docs, a join is pushed down only if all join predicates can be pushed down and **the tables in the join are from the same catalog**. Therefore `lake.silver.x JOIN pg.public.y` (Iceberg x Postgres) is **never** pushed down: Trino pulls the rows surviving per-side predicates over JDBC and joins locally. Cost is driven by how much the remote predicate shrinks the scan, not by join algorithm.

Design rules that follow:
1. Put the most selective filter on the remote side and verify it is pushed down.
2. Use `=` / `IN` / `!=` on strings (range predicates are not pushed down, below).
3. If the remote side is large and unselective, land it as a Bronze Iceberg table instead of joining live.
4. Verify with `EXPLAIN`: a pushed-down clause has no `ScanFilterProject` for that clause; a surviving `Aggregate` or `Join` operator means Trino does that work.

## Pushdown by Source

| Source | Documented pushdown |
|--------|---------------------|
| PostgreSQL | Join, limit, Top-N, aggregates (`avg`, `count`, `max`, `min`, `sum`, `stddev*`, `variance`, `var_*`, `covar_*`, `corr`, `regr_*`) |
| SQL Server | Join, limit, Top-N, aggregates (shorter list on its page) |
| MongoDB | **No Pushdown section on the connector page.** Only `query()` is pushed down in full |

MongoDB SQL surface: `INSERT`, `DELETE`, `CREATE TABLE [AS]`, `DROP TABLE`, `ALTER TABLE` (only `RENAME TO`, `ADD COLUMN`, `DROP COLUMN`), schema DDL, `COMMENT`. **No `UPDATE`, no `MERGE`.**

Docs caveat for JDBC connectors: an operation may not be pushed down if doing so risks correctness; the connector prioritizes correctness.

## Cost-Based Join Pushdown (JDBC connectors only)

| Property | Default | Note |
|----------|---------|------|
| `join-pushdown.enabled` | `true` | session `join_pushdown_enabled` |
| `join-pushdown.strategy` | `AUTOMATIC` | `EAGER` pushes even without statistics and "is only recommended for testing and troubleshooting purposes" |

"If no table statistics are available, join operation pushdown does not occur." It is silent. For PostgreSQL, statistics come from Postgres: run `ANALYZE table_schema.table_name;` in Postgres.

## String Predicates (PostgreSQL)

Range predicates (`>`, `<`, `BETWEEN`) on `CHAR`/`VARCHAR` are not pushed down (the remote may sort strings differently); `=`, `IN`, `!=` are. Opt-in override `postgresql.experimental.enable-string-pushdown-with-collate` (session `enable_string_pushdown_with_collate`) is labelled experimental.

```sql
-- ============================================================
-- Pushdown on string columns
-- ============================================================
SELECT * FROM nation WHERE name > 'CANADA';    -- not pushed down
SELECT * FROM nation WHERE name != 'CANADA';   -- pushed down
SELECT * FROM nation WHERE name = 'CANADA';    -- pushed down
```

## query() Pass-Through

MongoDB: `query(database, collection, filter)` takes native MongoDB syntax and the full query is pushed down. The JDBC connectors expose an analogous `query()` function on their pages (signature not captured in the notes). Use it when pushdown is insufficient, especially for MongoDB aggregation.

## MongoDB Schema Gotcha

MongoDB has no fixed schema, so a special collection in each database defines table schemas; the connector guesses types at startup. Credentials must be for a user with **write** access to that schema collection. Manage it as a real artifact.

## Quick Reference

| Need | Do |
|------|----|
| Join Iceberg to Postgres | Accept local join; filter remote side hard |
| Pushdown not happening on Postgres | `ANALYZE` in Postgres; check `EXPLAIN` |
| Aggregate over Mongo | `query()` function |
| MERGE target | Never a MongoDB catalog |

## Common Mistakes

### Wrong

```sql
-- assumes the join runs inside Postgres
SELECT * FROM lake.silver.orders o JOIN pg.public.customers c ON o.cid = c.id;
-- and sets join-pushdown.strategy=EAGER in production to "fix" it
```

### Correct

```sql
-- remote predicate pushed to Postgres; join is local
SELECT * FROM lake.silver.orders o
JOIN pg.public.customers c ON o.cid = c.id
WHERE c.region = 'EU';
```

## Related

- [catalog-configuration](../patterns/catalog-configuration.md)
- [architecture](architecture.md)
- [dbt-trino](../patterns/dbt-trino.md)
