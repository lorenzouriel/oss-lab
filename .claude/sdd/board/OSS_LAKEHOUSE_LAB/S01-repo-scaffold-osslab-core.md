---
id: S01
feature: OSS_LAKEHOUSE_LAB
title: "Scaffold the repo and the osslab package core"
status: ready
depends_on: []
agent: python-developer
files: [pyproject.toml, libs/osslab/pyproject.toml, libs/osslab/src/osslab/config.py, libs/osslab/src/osslab/contracts.py, libs/osslab/src/osslab/observability.py, tests/conftest.py, tests/unit/test_pipeline_spec.py]
updated: 2026-12-04
---

## Story 1: Scaffold the repo and the osslab package core (`pyproject.toml`, `libs/osslab/`)

**Description:** Creates the repository skeleton and the `osslab` package's three
dependency-free modules — typed config loading, contract loading, and Prometheus metrics.
This is the foundation: every later story imports `osslab.config`, and every container image
in S02–S09 `pip install`s this package. No other story can land before this one merges.
Manifest rows 4–8, 44–49 (partial), 99, 102.

**Actual Plan**

1. Create `pyproject.toml` at the repo root as a **workspace/tooling root only** — no package
   metadata. Sections: `[tool.ruff]` (`target-version = "py311"`, `line-length = 100`,
   `lint.select = ["E", "F", "I"]` — mirrors `../rcd-corp/pyproject.toml:49-54` so both repos
   lint identically), `[tool.pytest.ini_options]` with
   `testpaths = ["tests"]` and `markers = ["integration", "e2e"]`, and `[tool.mypy]` with
   `python_version = "3.11"`, `strict = true`, `files = ["libs/osslab/src"]`.
2. Create `libs/osslab/pyproject.toml` (manifest row 44): `name = "osslab"`,
   `requires-python = ">=3.11"`, setuptools backend, `[tool.setuptools.packages.find]`
   with `where = ["src"]`. Runtime deps: `pydantic>=2.6`, `pyyaml>=6.0.1`,
   `structlog>=24.1` (matches rcd-corp's logging convention), `prometheus-client>=0.20`.
   Declare three extras so container images install only what they need:
   `lakehouse = ["pyiceberg[pyarrow,s3fs]>=0.12.0"]`,
   `ingest = ["duckdb>=1.1.0", "pyarrow>=15.0.0"]`,
   `mutate = ["sqlalchemy>=2.0.0", "psycopg2-binary>=2.9.9", "numpy>=1.26.0"]`.
   Extras keep the mutator image free of pyiceberg and the Airflow image free of psycopg2.
3. Create the 6 package markers (manifest row 46): `libs/osslab/src/osslab/__init__.py` plus
   `lakehouse/`, `ingest/`, `dags/`, `connect/`, `flink/`, `mutate/` — note that is **7**
   directories if `osslab/` itself is counted; the manifest says 6 sub-packages. Export
   `__version__ = "0.1.0"` from the root marker; leave the rest empty.
4. Create `libs/osslab/src/osslab/config.py` (row 47). Pydantic v2 models mirroring
   DESIGN Code Pattern 3 exactly: `TableSpec(name: str, pk: list[str])` — `pk` is
   **required**, no default; `SourceSpec(system, format, root, path, discovery)` with
   `discovery: Literal["incremental", "full_refresh"]`; `BronzeSpec(namespace, write_mode,
   partition_by)`; `PipelineSpec(name, mode: Literal["batch","streaming"], schedule,
   source, bronze, tables)`. Add `load_pipeline_spec(spec_dir: Path) -> PipelineSpec`
   that reads `spec_dir / "pipeline.yml"` and expands `${VAR}` from `os.environ` via
   `string.Template.substitute` (so `${RCD_OUTPUT_DIR}` resolves, and a **missing** variable
   raises `KeyError` rather than silently yielding an empty path).
5. Create `libs/osslab/src/osslab/contracts.py` (row 48): `ColumnContract(name, type,
   nullable: bool = True)`, `TableContract(name, pk: list[str], columns: list[ColumnContract])`,
   `load_schema_contract(spec_dir: Path) -> dict[str, TableContract]` reading
   `spec_dir / "schema.yml"`. Add `business_columns(contract) -> set[str]` returning column
   names with the five lineage columns excluded — define the exclusion set **once** here as
   `LINEAGE_COLUMNS = frozenset({"_ingested_at", "_source_system", "_source_file", "_cdc_op",
   "_cdc_ts_ms", "_cdc_lsn", "_cdc_deleted"})`, since ADR-003 requires the AT-010 comparison
   to cover business columns only. S10's contract test imports this constant; nothing redefines it.
6. Create `libs/osslab/src/osslab/observability.py` (row 49) using `prometheus_client`:
   `rows_ingested_total = Counter("osslab_rows_ingested_total", ..., ["pipeline", "table"])`,
   `files_ingested_total = Counter("osslab_files_ingested_total", ..., ["pipeline", "table"])`,
   `bronze_freshness_seconds = Gauge("bronze_freshness_seconds", ..., ["table"])` — the metric
   name is fixed verbatim by the DESIGN Observability table. Expose
   `push(gateway: str | None = None)` that no-ops when `PROMETHEUS_PUSHGATEWAY` is unset, so
   unit tests and local runs never require a gateway. Use a module-level `structlog` logger.
7. Create `.env.example` (row 4) with every key from the DESIGN Configuration table verbatim:
   `COMPOSE_PROFILES`, `RCD_OUTPUT_DIR=../rcd-corp/output`, `RCD_PROFILE=demo`,
   `POSTGRES_USER=rcd`, `POSTGRES_PASSWORD=rcd`, `POSTGRES_DB=rcd_corp`,
   `S3_ACCESS_KEY=lakehouse`, `S3_SECRET_KEY=lakehouse-dev-secret`,
   `LAKEHOUSE_BUCKET=lakehouse`, `NESSIE_URI=http://nessie:19120/iceberg/main`,
   `TRINO_HOST=trino`, `TRINO_PORT=8080`, `MUTATE_INTERVAL=30`,
   `MUTATE_DELETE_RATE=0.01`, `FLINK_CHECKPOINT_INTERVAL=30s`, `FLINK_PARALLELISM=2`,
   `BRONZE_TARGET_FILE_SIZE_MB=128`, `MAINTENANCE_SNAPSHOT_RETENTION_DAYS=7`.
   Add `RCD_REPO_PATH=../rcd-corp` — S02 needs it as a Compose additional build context.
8. Create `.gitignore` (row 5: `.venv`, `output/`, `.env`, `__pycache__`, `.ruff_cache`,
   `.pytest_cache`, `target/`, `dbt_packages/`, `logs/`), `.dockerignore` (row 6: `.git`,
   `.venv`, `output`, `tests`, `docs`, `**/__pycache__`), `LICENSE` (row 7: MIT, matching
   `../rcd-corp/LICENSE`), and `libs/osslab/README.md` (row 45: why pipeline logic lives in an
   installable package and not in `dag.py` files — DAGs are 3 lines, per DESIGN Code Pattern 4).
9. Create `tests/conftest.py` (row 99) with fixtures `tmp_spec_dir` (writes a minimal
   `pipeline.yml`/`schema.yml` pair into `tmp_path`) and `sample_arrow_table` (a 3-row
   `pa.Table`). Do **not** add catalog fixtures here — S03 adds `iceberg_catalog` once
   `osslab.lakehouse.catalog` exists.
10. Create `tests/unit/test_pipeline_spec.py` (row 102) covering: a valid spec round-trips;
    a table entry with no `pk` raises `ValidationError`; `mode: "upsert"` raises
    `ValidationError`; `${RCD_OUTPUT_DIR}` expands from the environment; an **unset**
    variable raises `KeyError`; and `business_columns()` strips all seven lineage columns.
    pytest, matching rcd-corp's plain `def test_*` + `assert` idiom
    (`../rcd-corp/rcd_data/tests/test_routing.py`) — no classes, no unittest.

**Architecture**

```text
pyproject.toml (ruff/pytest/mypy only — no package here)
        │
libs/osslab/pyproject.toml ──▶ pip install -e libs/osslab[lakehouse|ingest|mutate]
        │                              ▲         ▲        ▲
        │                              S04/S08   S04      S06   (image installs)
        ▼
osslab/
  config.py      load_pipeline_spec()  → PipelineSpec   [${VAR} expands or KeyError]
  contracts.py   load_schema_contract() → TableContract
                 LINEAGE_COLUMNS ───────────────────────▶ S10 AT-010 test
  observability.py  rows_ingested_total, bronze_freshness_seconds{table}
```

**Acceptance Criteria**

- [ ] `pip install -e libs/osslab` succeeds on Python 3.11 with no extras installed
- [ ] `python -c "import osslab.config, osslab.contracts, osslab.observability"` succeeds with
      only the four base deps present — none of the three modules imports pyiceberg, duckdb,
      sqlalchemy or numpy
- [ ] `TableSpec` rejects a table entry with no `pk` key (required field, no default)
- [ ] `load_pipeline_spec` raises `KeyError` naming the variable when `${RCD_OUTPUT_DIR}` is
      unset — it never substitutes an empty string
- [ ] `LINEAGE_COLUMNS` is defined exactly once in the repo and contains all seven names
      (`_ingested_at`, `_source_system`, `_source_file`, `_cdc_op`, `_cdc_ts_ms`, `_cdc_lsn`,
      `_cdc_deleted`)
- [ ] The gauge is named `bronze_freshness_seconds` with a single `table` label, verbatim
- [ ] `observability.push()` is a no-op (no exception, no network call) when
      `PROMETHEUS_PUSHGATEWAY` is unset
- [ ] `.env.example` contains all 18 keys from the DESIGN Configuration table plus
      `RCD_REPO_PATH`, and `.env` is listed in `.gitignore`
- [ ] `ruff check .` and `mypy` pass clean; `pytest tests/unit/test_pipeline_spec.py` passes
      with ≥6 cases
- [ ] Zero new runtime dependencies beyond pydantic, pyyaml, structlog, prometheus-client
