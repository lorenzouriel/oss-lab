# dbt project

Silver and Gold transformations, executed by dbt on DuckDB against the Iceberg
catalog (PLAN.md 7.1). Bronze is written by the ingestion services; dbt only
declares it as a source.

| Path | Content |
|---|---|
| `models/bronze/<source>/` | `sources.yml` per source system + structural tests |
| `models/silver/<domain>/` | conformed, deduplicated entities; SCD2 where needed |
| `models/gold/<domain>/` | facts, dimensions, marts, KPIs |
| `macros/` | shared logic: SCD2, surrogate keys, ingestion metadata |
| `tests/` | custom SQL tests beyond `not_null`/`unique`/`relationships` |
| `seeds/` | small reference data only |

Bronze folders follow the seven source systems; Silver and Gold follow the eight
business domains (PLAN.md 3.1, 4.2).

Profile: copy [../config/processing/dbt/profiles.yml.example](../config/processing/dbt/profiles.yml.example).
The dbt-duckdb to Iceberg-REST path is unproven and must be tested for table
creation, incremental writes, schema evolution and concurrent commits before
Silver depends on it (PLAN.md 7.3, 18).
