# Iceberg DML

> **Purpose**: Partitioned CREATE, MERGE upsert, row-level delete semantics, time travel, metadata tables, schema evolution, table_changes limits
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

Trino's Iceberg connector supports `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, and `MERGE`. Row-level DML is **merge-on-read only**: position delete files on format v2, deletion vectors on v3. The mode is not selectable from Trino; there is no `delete_mode` / `update_mode` property.

## The Pattern

```sql
-- ============================================================
-- CREATE with hidden-transform partitioning
-- ============================================================
CREATE TABLE lake.silver.customer_orders (
  order_id BIGINT,
  order_date DATE,
  account_number BIGINT,
  customer VARCHAR,
  country VARCHAR)
WITH (partitioning = ARRAY['month(order_date)', 'bucket(account_number, 10)', 'country']);
-- Transforms documented: identity, year, month, day, hour, bucket(x, n), truncate(s, n)
-- Not documented in 484: void(), multi-argument transforms
-- Nested column: partitioning = ARRAY['"parent.child1"']
```

```sql
-- ============================================================
-- MERGE: Silver upsert (first matching WHEN clause wins)
-- ============================================================
MERGE INTO lake.silver.customers t
USING lake.bronze.customers_stream s
   ON t.customer_id = s.customer_id
 WHEN MATCHED AND s.op = 'd'
   THEN DELETE
 WHEN MATCHED AND s.updated_at > t.updated_at
   THEN UPDATE SET name = s.name, email = s.email, updated_at = s.updated_at
 WHEN NOT MATCHED AND s.op <> 'd'
   THEN INSERT (customer_id, name, email, updated_at)
        VALUES (s.customer_id, s.name, s.email, s.updated_at);
-- The query FAILS if one target row matches more than one source row.
-- Synopsis also allows: MERGE INTO target [ @ branch_name ] ...  (Iceberg table branch)
```

```sql
-- ============================================================
-- Deletes: partition delete vs row-level
-- ============================================================
-- Whole-partition delete (metadata-only) when WHERE uses only identity-transformed
-- partition columns and matches entire partitions:
DELETE FROM lake.silver.customer_orders WHERE country = 'US';
-- Anything else writes position delete files (v2) / deletion vectors (v3).
```

```sql
-- ============================================================
-- Time travel and rollback
-- ============================================================
SELECT * FROM lake.silver.customer_orders FOR VERSION AS OF 8954597067493422955;
SELECT * FROM lake.silver.customer_orders
  FOR TIMESTAMP AS OF TIMESTAMP '2022-03-23 09:59:29.803 Europe/Vienna';
SELECT * FROM lake.silver.customer_orders FOR VERSION AS OF 'historical-tag';  -- branch/tag name
-- Timestamp: latest snapshot taken before or at the timestamp is used.

SELECT snapshot_id FROM lake.silver."customer_orders$snapshots" ORDER BY committed_at DESC LIMIT 1;
ALTER TABLE lake.silver.customer_orders EXECUTE rollback_to_snapshot(8954597067493422955);

-- Atomic replace (new snapshot; earlier ones remain queryable):
-- CREATE OR REPLACE TABLE ... / CREATE OR REPLACE TABLE ... AS SELECT ...
```

```sql
-- ============================================================
-- Metadata tables (double quotes REQUIRED because of the $)
-- ============================================================
-- Set: $properties $history $metadata_log_entries $snapshots $manifests
--      $all_manifests $partitions $files $entries $all_entries $refs
SELECT count(*) AS files, avg(file_size_in_bytes) AS avg_bytes
FROM lake.silver."orders$files";                      -- small-file pressure
SELECT partition, record_count, file_count, total_size
FROM lake.silver."orders$partitions" ORDER BY total_size DESC LIMIT 20;  -- skew
-- $history omits snapshots that never became current; $snapshots lists all.
```

```sql
-- ============================================================
-- Changeable properties and schema evolution
-- ============================================================
ALTER TABLE t SET PROPERTIES format_version = 2;
ALTER TABLE t SET PROPERTIES partitioning = ARRAY[<existing partition columns>, 'new_col'];
-- SET PROPERTIES can change only: format, format_version, partitioning, sorted_by,
-- max_commit_retry, delete_after_commit_enabled, max_previous_versions,
-- object_store_layout_enabled, data_location
-- Type widening only: INTEGER->BIGINT, REAL->DOUBLE, DECIMAL(p,s)->DECIMAL(p2,s) with p2>p
```

## table_changes (CDF) Limits

`system.table_changes(schema_name => ..., table_name => ..., start_snapshot_id => ..., end_snapshot_id => ...)` does **not** support snapshots that include delete files ("Tables with delete files are not supported"), and does not compute net effect across snapshots. So it is unusable on any table that has been `MERGE`d, `UPDATE`d or `DELETE`d: append-only tables only.

## Quick Reference

| Need | Use |
|------|-----|
| Upsert | `MERGE INTO` (needs unique source match) |
| Drop a whole partition cheaply | `DELETE` on identity partition columns |
| Copy-on-write | Not available in Trino |
| Changes feed on mutated table | Not possible via `table_changes` |
| Inspect small files | `"t$files"` |

## Common Mistakes

### Wrong

```sql
CREATE TABLE t (id BIGINT) WITH (delete_mode = 'copy-on-write', update_mode = 'merge-on-read');
-- delete_mode / update_mode are NOT Trino table properties
```

Those are Spark-honoured Iceberg properties (`write.delete.mode`, `write.update.mode`); they could only be set via `extra_properties` (properties "not used by Trino") or by another engine. Do not write them into a Trino `WITH` clause.

### Correct

```sql
CREATE TABLE t (id BIGINT) WITH (format_version = 2);   -- merge-on-read is implicit
```

## Related

- [table-maintenance](table-maintenance.md)
- [iceberg-connector](../concepts/iceberg-connector.md)
- [lakehouse iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
