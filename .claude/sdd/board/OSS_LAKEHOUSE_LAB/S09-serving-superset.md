---
id: S09
feature: OSS_LAKEHOUSE_LAB
title: "Serve the Gold mart from Superset with zero manual setup"
status: backlog
depends_on: [S07]
agent: 
files: [platform/4-serving/superset/Dockerfile, platform/4-serving/superset/superset_config.py, platform/4-serving/superset/bootstrap/databases.yaml, platform/4-serving/superset/bootstrap/dashboards/revenue.yaml]
updated: 2026-12-04
---

## Story 9: Serve the Gold mart from Superset with zero manual setup (`platform/4-serving/superset/`)

**Description:** Puts a dashboard in front of `gold.mart_revenue_daily`, imported
automatically at boot so a reviewer sees a chart rather than a setup wizard. Depends on
Story 7 — the mart must exist before an import that references it can succeed. Assigned
`(general)`: no Superset specialist agent exists, which the DESIGN names as part of its
largest build-quality risk. Manifest rows 39–42.

**Actual Plan**

1. Create `platform/4-serving/superset/Dockerfile` (row 39) from `apache/superset:4.1.1`
   (pinned — Superset's `latest` changes metadata-migration behaviour between minors).
   `pip install trino[sqlalchemy]` only; nothing else. Superset is Apache-2.0, so no licence
   exception is needed for AT-015.
2. Create `platform/4-serving/superset/superset_config.py` (row 40):
   `SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]` (**no default** — a hardcoded fallback is
   the one secret that tends to survive into a public portfolio repo; add
   `SUPERSET_SECRET_KEY` to `.env.example` with a placeholder),
   `SQLALCHEMY_DATABASE_URI` pointing at a dedicated `superset` metadata volume,
   `FEATURE_FLAGS = {"EMBEDDED_SUPERSET": False, "DASHBOARD_RBAC": False}`,
   `TALISMAN_ENABLED = False` and `WTF_CSRF_ENABLED = True`. "No auth" in the DESIGN means
   no SSO and a single local admin — **not** `AUTH_ROLE_PUBLIC = "Admin"`, which would make a
   `127.0.0.1`-bound port an unauthenticated admin console for anything else on the host.
3. Create `platform/4-serving/superset/bootstrap/databases.yaml` (row 41): one Trino database
   named `trino-lakehouse` with
   `sqlalchemy_uri: trino://dbt@${TRINO_HOST}:${TRINO_PORT}/iceberg`, `expose_in_sqllab: true`,
   `allow_ctas: false`, `allow_dml: false` — BI reads Gold and never writes it.
4. Create `platform/4-serving/superset/bootstrap/dashboards/revenue.yaml` (row 42): a dashboard
   export bundle over `gold.mart_revenue_daily` with a dataset, two charts (revenue by day as
   a time series; revenue by channel as a bar) and the dashboard itself. Build it by creating
   the dashboard once in the UI and running `superset export-dashboards`, then commit the
   export — hand-writing the YAML's `uuid` graph is error-prone and the export is the
   supported format.
5. Add `superset` and a one-shot `superset-init` to the `serving` profile in `compose.yaml`.
   `superset-init` runs, in order: `superset db upgrade`,
   `superset fab create-admin` (idempotent, from env),
   `superset import-datasources -p bootstrap/databases.yaml`,
   `superset import-dashboards -p bootstrap/dashboards/revenue.yaml`, `superset init`, then
   exits 0. Gate it on `depends_on: {trino: {condition: service_healthy}}` **and** on the Gold
   mart existing — poll `SELECT 1 FROM iceberg.gold.mart_revenue_daily LIMIT 1` with a bounded
   timeout and fail loudly, because importing a dashboard whose dataset is missing produces a
   broken chart rather than an error.
6. Add `superset` to the `gold.yml` exposure Story 7 created, so the dbt docs graph shows the
   dashboard as a downstream consumer and a Gold model cannot be dropped silently.

**Architecture**

```text
make serving
  superset-init (one-shot, exits 0)
     db upgrade → create-admin → import-datasources → import-dashboards → init
         ▲ gated on: trino healthy AND SELECT 1 FROM iceberg.gold.mart_revenue_daily
         │           (import against a missing dataset yields a broken chart, not an error)
         ▼
  superset:4.1.1 + trino[sqlalchemy]   SECRET_KEY from env, no default
     └─ database "trino-lakehouse"  trino://dbt@trino:8080/iceberg  allow_dml=false
          └─ dashboard "revenue"  ──▶ iceberg.gold.mart_revenue_daily   [S07]
                  ▲
                  └── referenced by warehouse/models/gold/gold.yml exposure
```

**Acceptance Criteria**

- [ ] `make serving` brings Superset to healthy and `superset-init` **exits 0** without
      restarting
- [ ] The `revenue` dashboard renders charts with data after boot with **zero** manual setup
      steps — no login-then-configure, no datasource wizard
- [ ] Re-running `superset-init` is idempotent: no duplicate database, dataset, chart or
      dashboard appears
- [ ] `superset_config.py` reads `SECRET_KEY` from the environment with **no** hardcoded
      fallback, and `AUTH_ROLE_PUBLIC` is not set to `Admin`
- [ ] The Trino database has `allow_dml: false` and `allow_ctas: false`
- [ ] Superset's port binds `127.0.0.1`
- [ ] `superset-init` fails with a named cause if `gold.mart_revenue_daily` is absent, rather
      than importing a dashboard that renders empty
- [ ] `gold.yml` declares the Superset exposure and `dbt docs generate` shows the dependency
