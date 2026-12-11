#!/usr/bin/env python3
"""Phase 0 gate. Runs inside the docker network; exits non-zero on failure.

  1-5  OSS-004  Trino: CREATE SCHEMA / TABLE / INSERT / MERGE INTO / optimize
  6    OSS-024  pandas reads a real rcd-corp file from /sources as all-string
  7    OSS-006  PyIceberg commits that Arrow table to the catalog
  8    OSS-007  Trino reads back what PyIceberg committed  <-- THE GATE
"""
from __future__ import annotations

import os
import sys
import traceback
import uuid
from datetime import datetime, timezone

LAKEKEEPER = os.environ.get("LAKEKEEPER_URI", "http://lakekeeper:8181")
CATALOG_URI = f"{LAKEKEEPER}/catalog"
TRINO_HOST = os.environ.get("TRINO_HOST", "trino")
TRINO_PORT = int(os.environ.get("TRINO_PORT", "8080"))
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://seaweedfs:8333")
S3_ACCESS_KEY = os.environ.get("S3_ACCESS_KEY", "lakehouse")
S3_SECRET_KEY = os.environ.get("S3_SECRET_KEY", "lakehouse-secret")
S3_REGION = os.environ.get("S3_REGION", "local-01")
WAREHOUSE = os.environ.get("WAREHOUSE_NAME", "lakehouse")

SOURCES = os.environ.get("SOURCES_DIR", "/sources")
PROBE_CSV = f"{SOURCES}/csv/fx_rates.csv"

SCHEMA = "spike"
T_TRINO = "trino_written"
T_BRONZE = "file_fx_rates_probe"

BATCH_ID = str(uuid.uuid4())
results: list[dict] = []


def check(story: str, name: str, *, required: bool = True):
    """Record an outcome without letting one failure hide the rest."""

    def decorator(fn):
        try:
            detail = fn() or ""
            results.append(
                {"story": story, "name": name, "ok": True, "detail": str(detail), "required": required}
            )
            tag = "PASS" if required else "pass"
            print(f"  {tag}  {name}" + (f" -- {detail}" if detail else ""), flush=True)
        except Exception as e:
            first = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
            results.append(
                {"story": story, "name": name, "ok": False, "detail": first, "required": required}
            )
            tag = "FAIL" if required else "n/a "
            print(f"  {tag}  {name}\n        {first}", flush=True)
            if os.environ.get("SPIKE_TRACEBACK"):
                traceback.print_exc()
        return fn

    return decorator


# ---------------------------------------------------------------------- Trino
print("\n--- OSS-004  Trino -> Iceberg  [REQUIRED] ---")

import trino  # noqa: E402

conn = trino.dbapi.connect(host=TRINO_HOST, port=TRINO_PORT, user="spike", catalog="iceberg")


def tq(sql: str):
    cur = conn.cursor()
    cur.execute(sql)
    return cur.fetchall()


@check("OSS-004", "Trino CREATE SCHEMA")
def _():
    tq(f"CREATE SCHEMA IF NOT EXISTS iceberg.{SCHEMA}")
    return f"iceberg.{SCHEMA}"


@check("OSS-004", "Trino CREATE TABLE")
def _():
    tq(f"DROP TABLE IF EXISTS iceberg.{SCHEMA}.{T_TRINO}")
    tq(
        f"CREATE TABLE iceberg.{SCHEMA}.{T_TRINO} "
        "(id integer, label varchar) WITH (format = 'PARQUET')"
    )
    return T_TRINO


@check("OSS-004", "Trino INSERT")
def _():
    tq(f"INSERT INTO iceberg.{SCHEMA}.{T_TRINO} VALUES (1, 'one'), (2, 'two'), (3, 'three')")
    n = tq(f"SELECT count(*) FROM iceberg.{SCHEMA}.{T_TRINO}")[0][0]
    assert n == 3, f"expected 3 rows, got {n}"
    return "3 rows"


@check("OSS-004", "Trino MERGE INTO")
def _():
    tq(
        f"MERGE INTO iceberg.{SCHEMA}.{T_TRINO} t "
        "USING (VALUES (2, 'TWO'), (4, 'four')) AS s(id, label) ON t.id = s.id "
        "WHEN MATCHED THEN UPDATE SET label = s.label "
        "WHEN NOT MATCHED THEN INSERT (id, label) VALUES (s.id, s.label)"
    )
    rows = dict(tq(f"SELECT id, label FROM iceberg.{SCHEMA}.{T_TRINO} ORDER BY id"))
    assert rows.get(2) == "TWO", f"update did not apply: {rows}"
    assert rows.get(4) == "four", f"insert did not apply: {rows}"
    return f"{len(rows)} rows, update+insert both applied"


@check("OSS-004", "Trino optimize + expire_snapshots")
def _():
    tq(f"ALTER TABLE iceberg.{SCHEMA}.{T_TRINO} EXECUTE optimize")
    # Default minimum is 7 days; the lab lowers it to 0s in iceberg.properties.
    tq(
        f"ALTER TABLE iceberg.{SCHEMA}.{T_TRINO} "
        "EXECUTE expire_snapshots(retention_threshold => '0s')"
    )
    return "lab retention override in effect"


# ------------------------------------------------------ pandas as FILE READER
print("\n--- OSS-024  pandas reads a real rcd-corp file  [REQUIRED] ---")

import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402

arrow_table = None


@check("OSS-024", "pandas reads fx_rates.csv as all-string")
def _():
    global arrow_table

    if not os.path.exists(PROBE_CSV):
        raise AssertionError(
            f"{PROBE_CSV} not found. Is rcd-corp's output mounted read-only at "
            f"{SOURCES}? Generate it with: rcd-data generate --profile demo "
            "--seed 42 --sink native"
        )
    # keep_default_na=False: otherwise empty strings become NaN and the
    # all-string guarantee breaks.
    df = pd.read_csv(PROBE_CSV, dtype=str, keep_default_na=False)
    arrow_table = pa.Table.from_pandas(df, preserve_index=False)

    types = {f.name: str(f.type) for f in arrow_table.schema}
    non_str = {k: v for k, v in types.items() if v != "string"}
    assert not non_str, f"all-string did not hold: {non_str}"

    n = arrow_table.num_rows
    now = datetime.now(timezone.utc)
    for name, value, typ in (
        ("_source_system", "rcd_files", pa.string()),
        ("_source_format", "csv", pa.string()),
        ("_ingested_at", now, pa.timestamp("us", tz="UTC")),
        ("_batch_id", BATCH_ID, pa.string()),
    ):
        arrow_table = arrow_table.append_column(name, pa.array([value] * n, type=typ))

    assert n == 5760, f"expected fx_rates to have 5,760 rows at demo, got {n}"
    return f"{n:,} rows, {arrow_table.num_columns} cols, all string + provenance"


# ------------------------------------------------------- PyIceberg: the commit
print("\n--- OSS-006  PyIceberg commits the Arrow table  [REQUIRED] ---")


def rest_catalog():
    from pyiceberg.catalog.rest import RestCatalog

    return RestCatalog(
        "lake",
        **{
            "uri": CATALOG_URI,
            "warehouse": WAREHOUSE,
            "py-io-impl": "pyiceberg.io.pyarrow.PyArrowFileIO",
            "s3.endpoint": S3_ENDPOINT,
            "s3.access-key-id": S3_ACCESS_KEY,
            "s3.secret-access-key": S3_SECRET_KEY,
            "s3.region": S3_REGION,
            "s3.path-style-access": "true",
        },
    )


@check("OSS-006", "PyIceberg append (pandas -> Arrow -> commit)")
def _():
    assert arrow_table is not None, "no Arrow table: the reader check failed first"
    cat = rest_catalog()
    if (SCHEMA,) not in cat.list_namespaces():
        try:
            cat.create_namespace(SCHEMA)
        except Exception:
            pass
    ident = (SCHEMA, T_BRONZE)
    if cat.table_exists(ident):
        cat.drop_table(ident)
    tbl = cat.create_table(ident, schema=arrow_table.schema)
    tbl.append(arrow_table)
    # Not tbl.scan().to_arrow(): PyIceberg 0.12's Avro decoder fails on
    # Lakekeeper's gzip manifest list. Trino does the read-back below.
    snap = tbl.metadata.current_snapshot()
    assert snap is not None, "append produced no snapshot"
    added = int(snap.summary.get("added-records", -1))
    assert added == arrow_table.num_rows, f"snapshot says {added} added rows"
    return f"{added:,} rows committed, snapshot {snap.snapshot_id}"


# ------------------------------------------------------------------- THE GATE
print("\n--- OSS-007  Cross-engine visibility  [REQUIRED -- THE GATE] ---")


@check("OSS-007", "Trino reads what PyIceberg committed")
def _():
    n = tq(f"SELECT count(*) FROM iceberg.{SCHEMA}.{T_BRONZE}")[0][0]
    assert n == 5760, f"Trino sees {n} rows, expected 5,760"
    cols = {r[0] for r in tq(f"SHOW COLUMNS FROM iceberg.{SCHEMA}.{T_BRONZE}")}
    for c in ("_source_system", "_source_format", "_ingested_at", "_batch_id"):
        assert c in cols, f"provenance column {c} missing in Trino: {sorted(cols)}"
    batches = tq(f"SELECT DISTINCT _batch_id FROM iceberg.{SCHEMA}.{T_BRONZE}")
    assert len(batches) == 1 and batches[0][0] == BATCH_ID, f"batch id mismatch: {batches}"
    grain = tq(
        f"SELECT count(*) FROM (SELECT DISTINCT date, from_currency, to_currency "
        f"FROM iceberg.{SCHEMA}.{T_BRONZE})"
    )[0][0]
    assert grain == 5760, f"FX grain (date, from, to) not unique: {grain} distinct of 5,760"
    return "5,760 rows, provenance intact, FX grain unique"


# ---------------------------------------------------------------------- verdict
req = [r for r in results if r["required"]]
inf = [r for r in results if not r["required"]]
req_failed = [r for r in req if not r["ok"]]

print("\n" + "=" * 72)
print(f"PHASE 0 SPIKE: {sum(1 for r in req if r['ok'])}/{len(req)} required checks passed")
print("=" * 72)

for label, group in (("required", req), ("informational", inf)):
    if not group:
        continue
    by_story: dict[str, list[dict]] = {}
    for r in group:
        by_story.setdefault(r["story"], []).append(r)
    print(f"\n  {label}:")
    for story, rs in sorted(by_story.items()):
        n_ok = sum(1 for r in rs if r["ok"])
        if label == "required":
            mark = "ok  " if n_ok == len(rs) else "FAIL"
        else:
            mark = "ok  " if n_ok == len(rs) else "no  "
        print(f"    {mark}  {story}  {n_ok}/{len(rs)}")

if req_failed:
    print("\nFailed required checks:")
    for r in req_failed:
        print(f"  - [{r['story']}] {r['name']}\n      {r['detail']}")
    print("\nGATE NOT PASSED. Do not build bronze on an unproven write path.")
    sys.exit(1)

print(
    "\nGATE PASSED. pandas reads rcd-corp's files, PyIceberg commits them to\n"
    "Lakekeeper on SeaweedFS, and Trino reads them back with provenance intact.\n"
    "Record the commit mechanism and the reader choice in\n"
    "docs/adr/0001-file-ingestion-commit-mechanism.md (OSS-008)."
)
sys.exit(0)
