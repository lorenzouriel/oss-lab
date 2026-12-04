# dbt-trino

> **Purpose**: profiles.yml, materializations, incremental strategies, properties quoting, Nessie limits for Silver-to-Gold on Trino
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

dbt-trino 1.12.0 (source-verified) drives Trino for Silver-to-Gold. It is tested against **Trino 478** (README), not 484: an untested gap, not a known breakage. Confidence is 0.90 for that reason. Gold materializes as `table`, never `materialized_view` (unavailable on Nessie/REST catalogs).

## The Pattern

```yaml
# ============================================================
# profiles.yml (lab-shaped)
# ============================================================
lakehouse:
  target: dev
  outputs:
    dev:
      type: trino
      method: none
      host: trino
      port: 8080
      http_scheme: http
      user: dbt
      database: lake          # the Trino CATALOG; `catalog:` is an alias for `database:`
      schema: silver
      threads: 4
      session_properties:
        query_max_run_time: 30m   # catalog session props are catalog-qualified, e.g. lake.<prop>
```

```sql
-- ============================================================
-- Incremental merge model (Iceberg)
-- ============================================================
{{ config(
    materialized = 'incremental',
    incremental_strategy = 'merge',
    unique_key = 'order_id',            -- REQUIRED for merge (see mistakes)
    on_table_exists = 'replace',
    properties = {
      'format': "'PARQUET'",            -- raw SQL: strings need nested quotes
      'partitioning': "ARRAY['day(order_ts)']",
      'sorted_by': "ARRAY['order_id']"
    }
) }}

select * from {{ ref('bronze_orders') }}
{% if is_incremental() %}
  where order_ts > (select coalesce(max(order_ts), TIMESTAMP '1970-01-01 00:00:00') from {{ this }})
{% endif %}
```

```yaml
# ============================================================
# dbt_project.yml
# ============================================================
models:
  my_project:
    silver:
      +materialized: incremental
      +incremental_strategy: merge
      +on_table_exists: replace
      +properties:
        format: "'PARQUET'"
    # Native Nessie only (iceberg.catalog.type=nessie): no view support
    # +views_enabled: false
```

## Incremental Strategies

`valid_incremental_strategies == ["append", "merge", "delete+insert", "microbatch"]` (`impl.py`). With none configured an internal `default` is used, documented as append.

| Strategy | Emits | Notes |
|----------|-------|-------|
| `merge` | Real Trino `MERGE` (update on match, insert otherwise) | Honours `merge_update_columns` / `merge_exclude_columns`. **No `unique_key` -> plain `insert into ... select`** |
| `delete+insert` | `DELETE ... WHERE`, then `INSERT ... SELECT` | Composite `unique_key` list; use if key is not unique |
| `microbatch` | Adds `event_time` range predicates | Requires `event_time` on the model |
| `append` | Insert only | |

The Iceberg connector supports `MERGE`; the MongoDB connector does not, so a `merge` model must never target a MongoDB catalog.

## Table Materialization

`on_table_exists`: `rename` (default; temp table then renames), `drop`, `replace` (`CREATE OR REPLACE`; docs recommend it when the connector supports it), `skip`. Iceberg supports `CREATE OR REPLACE TABLE`, so `replace` is the fit for Iceberg models.

## Nessie Constraints

| Materialization | `iceberg.catalog.type=rest` | `=nessie` |
|-----------------|----------------------------|-----------|
| `table`, `incremental` | Works | Works; set `+views_enabled: false` |
| `view` | Works | **Fails**: "createView is not supported for Iceberg Nessie catalogs" |
| `materialized_view` | Unavailable | Unavailable |

Incremental temp relations (append/merge/default) are views by default, which is why `rest` is recommended. `view_security` defaults to `definer` (other: `invoker`).

## Other Limitations

- **Snapshots**: dbt `current_timestamp` is millisecond precision, unsupported by Iceberg `TIMESTAMP(3) WITH TIME ZONE`. Documented fix: `{% macro trino__current_timestamp() %}current_timestamp(6){% endmacro %}`.
- **Seeds**: batch size macro `trino__get_batch_size()` defaults to `1000` (Python HTTP header limit 65536 bytes); override to change.
- `database` / catalog: models materialize into the profile catalog unless overridden per model.

## Common Mistakes

### Wrong

```sql
{{ config(materialized='incremental', incremental_strategy='merge') }}   -- no unique_key
{{ config(table_type='iceberg') }}                                      -- not a dbt-trino config
{{ config(properties={'format': 'PARQUET'}) }}                          -- emitted raw: format = PARQUET
```

The first silently degrades to `insert into ... select` (duplicates, no error). `table_type` belongs to dbt-athena/dbt-spark; dbt-trino reads `properties`, `file_format`, `table_format` (`table_format` maps to the Hive connector's `type` property; on an Iceberg catalog do not set it). Specifying both `file_format` and `properties.format` raises an error.

### Correct

```sql
{{ config(incremental_strategy='merge', unique_key='order_id',
          properties={'format': "'PARQUET'"}) }}
```

## Related

- [iceberg-dml](iceberg-dml.md)
- [catalog-configuration](catalog-configuration.md)
- [iceberg-connector](../concepts/iceberg-connector.md)
- [nessie](../../nessie/index.md)
