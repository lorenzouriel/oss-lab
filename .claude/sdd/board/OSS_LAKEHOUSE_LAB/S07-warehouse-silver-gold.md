---
id: S07
feature: OSS_LAKEHOUSE_LAB
title: "Build Silver and Gold with dbt-trino from one CDC log"
status: backlog
depends_on: [S04, S05]
agent: dbt-specialist
files: [warehouse/dbt_project.yml, warehouse/profiles.yml, warehouse/macros/cdc_latest.sql, warehouse/macros/cdc_scd2.sql, warehouse/macros/iceberg_table.sql, warehouse/models/silver/scd_orders.sql, warehouse/models/gold/sales/mart_revenue_daily.sql, libs/osslab/src/osslab/dags/warehouse.py, pipelines/_platform/warehouse_dag.py, pipelines/_platform/bronze_watcher_dag.py]
updated: 2026-12-04
---

## Story 7: Build Silver and Gold with dbt-trino from one CDC log (`warehouse/`, `pipelines/_platform/`)

**Description:** Turns the Bronze change log into current-state staging, SCD2 history,
conformed dimensions and a BI mart — all from the same append-only log, with no
`dbt snapshot` anywhere (ADR-002). Also wires the asset trigger that makes Silver follow
Bronze. This is where AT-003, AT-004 and the SCD2 quality gate are actually satisfied.
Prerequisite for Story 9 (Superset reads the Gold mart). Manifest rows 59, 77, 79–98.

**Actual Plan**

1. Create `warehouse/profiles.yml` (row 80) with one `trino` target: `method: none`,
   `user: dbt`, `host: {{ env_var('TRINO_HOST') }}`, `port`, `catalog: iceberg`,
   `schema: silver`, `threads: 4`, `http_scheme: http`. Create `warehouse/packages.yml`
   (row 81) with `dbt_utils` only. Create `warehouse/dbt_project.yml` (row 79) with per-layer
   materializations from the DESIGN Incremental Strategy table: `silver/stg` → `view`,
   `silver` → `incremental`, `silver/core` → `incremental`/`table`, `gold` → **`table`**.
   Gold is never `materialized_view`: ADR-011 establishes that materialized views are
   unavailable on **both** the `nessie` and `rest` catalog types. Set
   `+views_enabled: true` (the default) — it is the reason ADR-011 chose `rest`.
2. **Run `dbt parse` and a one-model `dbt build` against Trino 484 as the first task in this
   story, before writing any model.** dbt-trino 1.12.0's README claims testing against Trino
   **478**; 484 is an untested gap. Finding a breakage here costs one task; finding it at Gold
   costs the story.
3. Create `warehouse/macros/cdc_latest.sql` (row 85) from DESIGN Code Pattern 6, which
   revision 1.3 corrected: `select * exclude (_rn)` was DuckDB/Snowflake syntax and Trino has
   no `EXCLUDE`/`EXCEPT` projection form. The pattern now reads
   `select {{ dbt_utils.star(from=source_relation, except=["_rn"]) }} from ranked where _rn = 1
   and not _cdc_deleted` — `dbt_utils` is already a dependency. Verify against Trino before
   assuming any variant works. Keep `row_number() over (partition by <pk> order by _cdc_lsn
   desc)` and the `not _cdc_deleted` filter exactly: ordering is by LSN (ADR-003), never by
   `_cdc_ts_ms`, because a 30-second mutator tick makes millisecond collisions likely.
4. Create `warehouse/macros/cdc_scd2.sql` (row 86) from DESIGN Code Pattern 6, which
   revision 1.3 corrected in two places that would otherwise fail or silently misbehave on
   Trino — keep both fixes:
   (a) the fingerprint `{{ tracked_cols | join(" || '|' || ") }}` concatenates a `double`
   (`total`) with `||`, which Trino rejects — cast each column individually:
   `{% for c in tracked_cols %}cast({{ c }} as varchar){{ " || '|' || " if not loop.last }}
   {% endfor %}`;
   (b) `from_unixtime(_cdc_ts_ms / 1000)` is **integer division** on a bigint and truncates to
   whole seconds, so two updates inside the same second collapse to an identical `valid_from`
   and the "0 overlapping windows" gate becomes ambiguous — use `from_unixtime(_cdc_ts_ms /
   1e3)` to keep milliseconds. Keep the `lag`-fingerprint filter (only rows where a tracked
   column actually changed), `lead(_event_ts)` as `valid_to`, `lead(...) is null as is_current`
   and `_cdc_deleted as is_deleted`, all ordered by `_cdc_lsn`.
5. Create `warehouse/macros/iceberg_table.sql` (row 87): emit `partitioning` and
   `format_version = 2` (ADR-008) plus `write.target-file-size-bytes` from
   `BRONZE_TARGET_FILE_SIZE_MB`. Pass table properties through dbt-trino's **`properties`**
   config. Do **not** use `table_type` (not a dbt-trino config — it belongs to
   dbt-athena/dbt-spark) and do **not** set `table_format` on an Iceberg catalog. Never set
   both `file_format` and `properties.format` — that raises an error.
6. Create `warehouse/models/sources/bronze_postgres.yml` (row 83) and
   `bronze_files.yml` (row 84) declaring the Bronze tables, with
   `freshness: {warn_after: {count: 5, period: minute}}` for CDC and `1 hour` for files,
   `loaded_at_field: _ingested_at`, per the DESIGN Data Quality Gates table.
7. Create the three `silver/stg` models as **views** (rows 88–90):
   `stg_pg__orders.sql`, `stg_pg__customers.sql` (both `{{ cdc_latest(source('bronze',
   '<t>'), ['id']) }}`) and `stg_files__web_sessions.sql` (`['session_id']`, **not** `id` —
   AT-014). **Open Question #2 default:** three hand-written models in M1, no codegen macro —
   the boilerplate only becomes a problem at M2's ~50 models; confirm at `/define` before
   M2 multiplies it. If a Silver build exceeds ~2 minutes, materialize these as incremental
   tables — the DESIGN names that as the first expected tuning change.
8. Create `warehouse/models/silver/scd_orders.sql` (row 91) exactly as DESIGN Code Pattern 6
   ends: `{{ config(materialized='incremental', incremental_strategy='merge',
   unique_key=['id', 'valid_from']) }}` then `{{ cdc_scd2(source('bronze', 'orders'), ['id'],
   ['status', 'total', 'currency']) }}`. `unique_key` is **mandatory**: dbt-trino's `merge`
   strategy with no `unique_key` silently degrades to `insert into ... select`, duplicating
   rows with no error. Partition by `days(valid_from)`.
9. Create `warehouse/models/silver/core/dim_customer.sql` (row 92),
   `fct_orders.sql` (row 93, `incremental`/`merge`, `unique_key='id'`, partitioned
   `days(date)`) and `warehouse/models/gold/sales/mart_revenue_daily.sql` (row 95,
   `materialized='table'`). Note for `dim_product` in M2: `products` is keyed on **`sku`**
   (`../rcd-corp/docs/sources/postgres.md:108`), the second exception to the `id` convention
   the DEFINE does not record.
10. Create `warehouse/models/silver/silver.yml` (row 94) and `gold/gold.yml` (row 96) with the
    gates from the DESIGN table: `not_null` on every Bronze PK, `unique` on each `stg_` PK,
    `relationships` on `fct_orders.customer_id → dim_customer.id`, plus a `gold.yml` exposure
    pointing at the Superset dashboard Story 9 creates. Add the two documented traps as
    **tests that assert the trap**, not as fixes: `bounced == (pages_viewed = 1)` holds, and a
    naive `web_sessions.utm_campaign = campaigns.id` join returns **0** rows.
11. Create `warehouse/tests/assert_scd2_no_overlap.sql` (row 97) — a singular test returning
    rows where, for one `id` ordered by `valid_from`, the previous `valid_to` exceeds the next
    `valid_from`; and `assert_no_orphan_order_items.sql` (row 98). Both must return 0 rows.
12. Create `libs/osslab/src/osslab/dags/warehouse.py` (row 59): `build_dbt_dag()` with
    `schedule=[bronze_asset(t) for t in CDC_TABLES + FILE_TABLES]` (AND semantics in Airflow 3),
    running `dbt build --select silver` → `dbt build --select gold` → `dbt test` as three
    `BashOperator` tasks. On test failure the DAG fails and Gold keeps its last good state.
    Create `pipelines/_platform/warehouse_dag.py` (row 77) as the 3-line factory call.
13. **Open Question #5 — proposed default, flag before hardcoding.** Flink cannot emit Airflow
    assets (A-007), so nothing currently updates `Asset("iceberg://bronze/orders")` and the dbt
    DAG would never fire. Add `libs/osslab/src/osslab/dags/watcher.py` and
    `pipelines/_platform/bronze_watcher_dag.py` (**manifest rows 121 and 122**, added in
    revision 1.3 and marked *proposed*): a DAG on `*/2 * * * *` that reads each CDC Bronze table's current snapshot id
    through `osslab.lakehouse.catalog` and, when it differs from the last seen id, runs a
    `@task(outlets=[bronze_asset(table)])` so the asset updates. State lives in the same
    `bronze._ingest_state` table (ADR-006's principle: offsets in the lakehouse, not on local
    disk). Chosen over an Airflow asset watcher (not available for Iceberg snapshots in the
    documented Airflow 3 API) and over Flink calling the Airflow REST API (puts orchestrator
    coupling in the data plane, which ADR-007 forbids). Polling is observable and fails loudly;
    confirm the approach at `/define` before it hardens.
14. Create `warehouse/README.md` (row 82): why there is no `snapshots/` directory
    (ADR-002 — `dbt snapshot` samples current state and would lose every intra-run version a
    30-second mutator produces), that AT-003's target is `silver.scd_orders` not
    `snapshots.scd_orders`, the three macro corrections from steps 3–4 and why each was needed,
    and the Gold-is-a-table rule.

**Architecture**

```text
Asset("iceberg://bronze/<t>")  ◄── files DAG outlets [S04]
          ▲
          └── bronze_watcher_dag (*/2) polls Iceberg snapshot id  [OQ#5 proposed]
          │
          ▼  schedule=[assets...]  (AND)
warehouse DAG:  dbt build --select silver ─▶ dbt build --select gold ─▶ dbt test
          │
  bronze.orders (append-only change log, every c/u/d row)
     ├─ cdc_latest(['id'])  row_number by _cdc_lsn desc, drop _cdc_deleted  ─▶ silver.stg_pg__orders  (view)
     └─ cdc_scd2(['id'], ['status','total','currency'])                     ─▶ silver.scd_orders (incremental, merge, unique_key=[id,valid_from])
                 lag-fingerprint (cast each col) + lead(_event_ts) → valid_to     │
                                                                                  ▼  assert_scd2_no_overlap = 0
  silver.core.dim_customer + fct_orders ─▶ gold.mart_revenue_daily  (TABLE, never MV)
```

**Acceptance Criteria**

- [ ] `dbt parse` and `dbt build` succeed against **Trino 484** with dbt-trino 1.12.0; any
      incompatibility is recorded in `warehouse/README.md` rather than worked around silently
- [ ] `warehouse/snapshots/` does not exist and `dbt snapshot` appears nowhere in the repo
- [ ] `cdc_latest` contains no `EXCLUDE` or `EXCEPT` projection syntax and runs on Trino
- [ ] `cdc_scd2` casts every tracked column to `varchar` before concatenation, and divides
      `_cdc_ts_ms` by `1e3` (not `1000`), so sub-second updates get distinct `valid_from` values
- [ ] After the mutator has advanced one order twice, `silver.scd_orders` holds **≥2 versions**
      of that `id` with non-overlapping `valid_from`/`valid_to` (AT-003)
- [ ] `assert_scd2_no_overlap` returns **0** rows
- [ ] After a mutator `DELETE`, the customer is **absent** from `silver.core.dim_customer`
      while its `scd_` history is retained with `is_deleted = true` (AT-004)
- [ ] Every `incremental` model with `incremental_strategy='merge'` declares a `unique_key`;
      zero models rely on the silent `insert into ... select` degradation
- [ ] `stg_files__web_sessions` is keyed on `session_id`; no Silver model assumes `id` for it
- [ ] No model uses `materialized_view`; no model sets `table_type`; no model sets both
      `file_format` and `properties.format`
- [ ] `assert_no_orphan_order_items` returns 0 rows and the `relationships` test passes
- [ ] The `utm_campaign → campaigns.id` test asserts **0** matching rows (trap documented,
      not silently "fixed")
- [ ] `pipelines/_platform/warehouse_dag.py` is ≤5 lines
- [ ] The warehouse DAG fires within 5 minutes of a Bronze table gaining a new snapshot,
      without any manual trigger
