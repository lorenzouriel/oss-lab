# `data_gen/` — vendored source-data generator

A reduced fork of [`rcd-corp`](../../rcd-corp)'s `rcd_data` package, carrying **only the logic and
tables this lakehouse ingests**. Vendoring it means oss-lab can change its own source landscape
without touching the upstream project, which stays read-only by design.

| | |
|---|---|
| Upstream | `~/Workspace/Projects/labs/rcd-corp`, package `rcd_data` |
| Forked at | commit `2bd0fdf` (2026-12-02) |
| License | MIT — same author (Copyright (c) 2026 Lorenz Uriel); see upstream `LICENSE` |
| CLI | `data-gen` (upstream: `rcd-data`) |

## What this produces

**49 tables across 6 destinations** — exactly the scope in
[PLAN.md](../docs/PLAN.md), unchanged from upstream's routing for those tables:

| Destination | Tables |
|---|---|
| Postgres | 16 |
| SQL Server | 9 |
| MongoDB | 13 |
| Parquet | 6 |
| CSV | 3 |
| XLSX | 2 |

Upstream routes **55** tables; the 6 OTel-routed ones are out of scope here.

## What was dropped, and why

| Dropped | Reason |
|---|---|
| `generators/observability.py` | All 6 of its tables are OTel-routed (`errors`, `security_events`, `app_logs`, `api_requests`, `deployments`, `machine_telemetry`). The OTel zone — and the `ops_mart` that depended on it — is out of scope. |
| `sinks/otel_sink.py` (29 KB) | Nothing routes to OTel any more. Needed `opentelemetry-sdk` + the OTLP gRPC exporter, both now absent from `pyproject.toml`. |
| `sinks/jsonl_sink.py` | JSON/JSONL ingestion is a deliberate *Open item* in the plan, not a v1 feature. |
| `api/` (~90 KB, 25 files) | Upstream's REST/GraphQL layer over 16 Postgres tables. Bronze reaches Postgres through **Trino's connector**, so the API is dead weight — and dropping it removes `fastapi`, `uvicorn`, `strawberry-graphql` and `httpx`. The `serve` command went with it. |
| `main.py`'s `serve` command | Entry point for the deleted `api/`. |
| `generate_chunked()` on `ManufacturingGenerator` | Only produced `machine_telemetry` (OTel). |
| The `loadtest` profile | Its three extra tables were all OTel-routed, and the plan targets `demo`. Out of scope per the plan's *Open items*. |
| `tests/test_api.py`, `tests/test_otel_sink.py` | Tested the two things above. |

Two constants are now deliberately **empty** rather than deleted, so the call signatures stay
source-compatible with upstream and a future re-sync is a smaller diff:

- `routing.LOADTEST_ONLY` — all three former members were OTel-routed.
- `generators/base.HIGH_VOLUME_TABLES` — likewise. Bronze does its own partitioning by
  `_ingested_at`, so the generator partitioning nothing is the correct outcome here.

## One deliberate behaviour change from upstream

`generators/base.py` imported all six sinks at **module scope**, so merely importing the package
required `sqlalchemy`, `psycopg2`, `pyodbc` and `pymongo`. Each sink is now imported **on first
use** (`_SINK_CLASSES` + `_sink()`), because:

- `pyodbc` needs system unixODBC headers to build and is the one dependency here that will not
  install from a wheel on a bare machine;
- the plan's **tier-1 tests must need nothing** — no infrastructure and no database drivers.

So a file-only run and the whole tier-1 suite work on the base install. Database drivers are
extras:

```bash
pip install -e .                 # file sinks only: csv, xlsx, parquet
pip install -e '.[native]'       # all 6 destinations
pip install -e '.[postgres]'     # or one at a time
```

A missing driver now raises a pointed `ImportError` naming the extra to install, instead of
failing at `import data_gen`.

## Usage

```bash
data-gen generate --profile demo --seed 42 --sink csv      # files only, no DB needed
data-gen generate --profile demo --seed 42 --sink native   # per-table routing, needs [native]
data-gen validate
```

`--sink native` sends each table to the single destination declared in
[`routing.py`](routing.py)'s `TABLE_ROUTES` — this is what reproduces the six-store source
landscape the lakehouse ingests.

## Re-syncing with upstream

`routing.py` is the contract: if upstream adds a table, it appears in `TABLE_ROUTES` and
`validate_routes()` will flag any generator/route mismatch. Run `data-gen validate` after any
re-sync, and re-check this file's drop table — the dropped modules are the only places where this
fork deliberately diverges.
