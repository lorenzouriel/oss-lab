# ADR 0001 — File ingestion is pandas → pyarrow → PyIceberg, not DuckDB

- **Status:** Accepted
- **Date:** 2026-12-11
- **Deciders:** Lorenzo
- **Supersedes / superseded by:** —
- **Related:** [ADR 0002](0002-source-data-provenance.md), `PLAN.md § Phase 0`, `EPIC-00`

## Context

CSV/XLSX/Parquet must land in Iceberg bronze. Trino cannot read XLSX, so something else reads files.
The plan named DuckDB, attached to Lakekeeper as a second Iceberg-writing engine, with
"DuckDB → Arrow → PyIceberg" as a documented fallback.

Two spike runs produced the evidence:

| Option | Reader | Commit | Cost |
|---|---|---|---|
| A — DuckDB direct | `read_csv` / `read_xlsx` / glob | `ATTACH` + `INSERT INTO` | `iceberg` + `httpfs` extensions, an S3 secret, `AUTHORIZATION_TYPE 'none'`, a second engine in the catalog |
| B — DuckDB + PyIceberg | same | `table.append()` | same extensions, minus the catalog attachment |
| **C — pandas + PyIceberg** | `read_csv` / `read_excel` / `read_parquet` | `table.append()` | one library import |

## Decision

**Option C.** pandas reads the file, pyarrow carries it, PyIceberg `table.append()` commits to
Lakekeeper. One Airflow task. **Only `append` is sanctioned** — no update, delete or merge on
file-bronze; bronze is append-only with batch provenance.

DuckDB leaves the stack entirely.

## Why

**Nothing ever queried DuckDB.** Trino is the only surface dbt, Superset and the agents talk to. So
DuckDB's job was never "be an engine" — it was "read a file". Measured against that job it cost an
Iceberg extension, an httpfs extension, an S3 secret, an `oauth2` workaround and a 403 on commit, to
do what `pd.read_csv` does in one line.

Once the fallback (B) is adopted, DuckDB is a *file reader* and nothing more — and at `demo` scale
(~200k rows, largest file 5,760 rows) its reader advantages are unreachable.

**What option C gives up, honestly:** pandas holds the whole file in memory and cannot spill to disk;
DuckDB can. At `demo` scale that is irrelevant. If a profile ever arrives where it is not, the reader
is one function behind a seam — swap `pandas` for `pyarrow.dataset` or DuckDB *as a library* and the
commit path does not change. That is the real benefit of C: the commit mechanism is independent of
the reader.

## Consequences

### Required configuration

| Setting | Value | Why |
|---|---|---|
| warehouse `sts-enabled` | `false` | SeaweedFS has no STS/AssumeRole; `true` fails warehouse creation when Lakekeeper probes |
| warehouse `remote-signing-enabled` | `false` | `true` forces `py-io-impl: FsspecFileIO` on every client, which needs `s3fs` and breaks the writer |
| `py-io-impl` | `pyiceberg.io.pyarrow.PyArrowFileIO` | pyarrow is already present for the Arrow handoff |
| SeaweedFS | **≥ 4.x** | see below |
| pandas read | `dtype=str`, `keep_default_na=False` | all-varchar bronze; without the second, empty strings become `NaN` |

### SeaweedFS must be ≥ 4.x

On 3.80 an `aws-chunked` upload is stored **with its HTTP chunk framing intact**: the manifest Avro
begins `706\r` instead of `Obj\x01`. Neither Trino nor PyIceberg can read it back. Upstream fixed
this after 3.80 — [#11766](https://github.com/seaweedfs/seaweedfs/issues/11766) accepts signed
streaming uploads when IAM is disabled, [#11528](https://github.com/seaweedfs/seaweedfs/issues/11528)
stops storing `aws-chunked` as a content encoding.

**Symptom to recognise:** Trino says `Error processing metadata for table` while
`SELECT * FROM "<table>$snapshots"` still works. That metadata comes inline from Lakekeeper, so only
the S3-resident Avro is corrupt. Check the object's first four bytes before suspecting Iceberg.

### PyIceberg's reader is not usable for verification

PyIceberg 0.12's Avro decoder raises `Negative size passed to PyBytes_FromStringAndSize` on
Lakekeeper's gzip manifest list. `tbl.scan().to_arrow()` therefore fails even when the append
succeeded. Verify with the snapshot summary's `added-records`, and read back through **Trino** —
which is the honest check anyway, since Trino is what reads bronze.

### Downstream

- `ingestion/files/` is a Python package, not SQL files. No `load_*.sql`.
- `tests/ingestion/test_file_loader.py` is pure pytest over the pandas reader against committed
  fixtures — tier 1, needs no containers and no rcd-corp.
- File-bronze remains the one deliberate gap in the dbt lineage graph, stitched in `OSS-095`.
- The Parquet small-file fix still comes free: one glob read → one Iceberg append.
