# Table Maintenance

> **Purpose**: optimize, optimize_manifests, expire_snapshots, remove_orphan_files, drop_extended_stats, min-retention gotcha, lab overrides
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

Iceberg maintenance runs through `ALTER TABLE name EXECUTE command [(param => value, ...)] [WHERE expression]`; commands are per-connector. The Iceberg connector's surface in 484: `optimize`, `optimize_manifests`, `expire_snapshots`, `remove_orphan_files`, `drop_extended_stats`, plus `rollback_to_snapshot`. Confidence is 0.90: command syntax and the retention gotcha are verbatim from the docs, but the recommended run order and the concurrent-writer warning are derived/inferred (marked below).

## The Pattern

```sql
-- ============================================================
-- optimize: merge small files (default file_size_threshold = 100MB)
-- ============================================================
ALTER TABLE lake.silver.orders EXECUTE optimize;
ALTER TABLE lake.silver.orders EXECUTE optimize(file_size_threshold => '128MB');
-- one-off sort order for rewritten files only (table sorted_by unchanged)
ALTER TABLE lake.silver.orders EXECUTE optimize (sorted_by => ARRAY['order_date']);
-- restrict to partitions
ALTER TABLE lake.silver.orders EXECUTE optimize WHERE country = 'US';
-- Per partition, files below the threshold are merged if >1 data file exists, or
-- if at least one data file has delete files attached.
-- Metrics: rewritten_data_files_count, removed_delete_files_count, added_data_files_count

-- ============================================================
-- optimize_manifests: cluster manifests by partition columns
-- ============================================================
ALTER TABLE lake.silver.orders EXECUTE optimize_manifests;
-- Max manifest size: Iceberg table property commit.manifest.target-size-bytes

-- ============================================================
-- expire_snapshots
-- ============================================================
ALTER TABLE lake.silver.orders EXECUTE expire_snapshots(retention_threshold => '7d');
-- optional: retain_last (default 1), clean_expired_metadata (default false)

-- ============================================================
-- remove_orphan_files
-- ============================================================
ALTER TABLE lake.silver.orders EXECUTE remove_orphan_files(retention_threshold => '7d');
-- Metrics: processed_manifests_count, active_files_count, scanned_files_count,
--          deleted_files_count, deleted_bytes

-- ============================================================
-- drop_extended_stats (needed before re-ANALYZE of a column subset
-- if stats were previously collected for all columns)
-- ============================================================
ALTER TABLE lake.silver.orders EXECUTE drop_extended_stats;
```

## The Min-Retention Gotcha

`retention_threshold` must be **greater than or equal to** the catalog's `iceberg.expire-snapshots.min-retention` / `iceberg.remove-orphan-files.min-retention` (both default `7d`), otherwise the procedure fails:

```text
Retention specified (1.00d) is shorter than the minimum retention configured in the system (7.00d).
```

```properties
# ============================================================
# Persistent override (catalog file)
# ============================================================
iceberg.expire-snapshots.min-retention=1h
iceberg.remove-orphan-files.min-retention=1h
```

```sql
-- ============================================================
-- Per-session override (session properties are catalog-scoped)
-- ============================================================
SET SESSION lake.expire_snapshots_min_retention = '0s';
SET SESSION lake.remove_orphan_files_min_retention = '0s';
ALTER TABLE lake.silver.orders EXECUTE expire_snapshots(retention_threshold => '0d');
-- Same pattern appears in Trino's own test suite (BaseIcebergConnectorSmokeTest).
```

## Recommended Order (derived, not documented)

1. `optimize` - compact data files, resolve delete files.
2. `optimize_manifests` - cluster manifests after the rewrite.
3. `expire_snapshots` - after `optimize`, so superseded snapshots can go.
4. `remove_orphan_files` - last; it only sees files unreferenced by any live snapshot.

Diagnose first with `"orders$files"` (small files), `"orders$snapshots"` (snapshot sprawl) - see [iceberg-dml](iceberg-dml.md).

## Cautions

- **Inference, not in Trino docs**: `remove_orphan_files` removes files "not linked from metadata files"; a concurrent external writer (e.g. Flink) may have uncommitted files that look orphaned. Use a `retention_threshold` longer than the longest commit window or run when writers are quiesced. Docs do not address this.
- `gc_enabled` table property (default `true`): if another writer sets `gc.enabled=false`, expiring snapshots and removing orphan files are blocked.
- Materialized-view maintenance (`ALTER MATERIALIZED VIEW EXECUTE`) is moot here: MVs are unavailable on Nessie/REST catalogs.

## Quick Reference

| Command | Key parameter | Default |
|---------|---------------|---------|
| `optimize` | `file_size_threshold` | `100MB` |
| `expire_snapshots` | `retention_threshold` | must be >= min-retention (`7d`) |
| `remove_orphan_files` | `retention_threshold` | must be >= min-retention (`7d`) |

## Common Mistakes

### Wrong

```sql
ALTER TABLE lake.silver.orders EXECUTE expire_snapshots(retention_threshold => '1d');
-- fails with default min-retention 7d
```

### Correct

```sql
ALTER TABLE lake.silver.orders EXECUTE expire_snapshots(retention_threshold => '7d');
-- or lower iceberg.expire-snapshots.min-retention (catalog) / expire_snapshots_min_retention (session)
```

## Related

- [iceberg-dml](iceberg-dml.md)
- [catalog-configuration](catalog-configuration.md)
- [architecture](../concepts/architecture.md)
