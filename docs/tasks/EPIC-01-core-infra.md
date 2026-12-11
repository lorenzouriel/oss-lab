# EPIC-01 — Core infrastructure & CI harness (Phase 1)

**Points:** 26 · **Depends on:** EPIC-00 · **Blocks:** EPIC-02 onward

## Goal

Turn the spike into a repeatable stack: compose profiles that respect this host's memory ceiling,
Trino catalogs for all four sources, the Iceberg namespaces, and a CI harness that exists *from now on*
rather than being bolted on at the end.

---

### OSS-010 — Repo skeleton + env + Makefile
**Points:** 2 · **Depends on:** —

**Acceptance criteria**
- [ ] Layout matches [PLAN.md § Repo layout](../PLAN.md).
- [ ] `.env.example` committed; `.env` gitignored; `cp .env.example .env` is enough to start.
- [ ] `make help` lists every target with a description.
- [ ] Targets: `venv`, `core-up`, `core-down`, `core-reset`, `core-logs`, `ps`, `bootstrap`, `spike`.

**Watch out**
- `core-up` must wait on Trino's `"starting":false` flag, not just `/v1/info` — Trino answers that
  endpoint well before it can serve queries. Put the wait in `infra/scripts/wait_for_trino.sh`, not inline in
  the Makefile, so the shell stays readable.

---

### OSS-011 — Compose profiles with memory limits
**Points:** 5 · **Depends on:** OSS-010

Five files: `core`, `orchestration`, `bi`, `gov`, `ai`.

**Acceptance criteria**
- [ ] `core` = SeaweedFS + Lakekeeper(+PG) + Trino, and is independently usable.
- [ ] Each service has an explicit `mem_limit`.
- [ ] All join `rcd-corp_default` as an **external** network.
- [ ] `docker compose config -q` passes for every profile.
- [ ] README documents which profiles can be up simultaneously.

**Watch out**
- **Host RAM is the binding constraint: ~7.3 GB free of 30 GB.** OpenSearch (gov) and ClickHouse (ai)
  cannot both be up alongside Airflow. This split is a hard requirement, not a convenience.
- **Trino's image derives heap from `MaxRAMPercentage`, so `mem_limit` *is* the heap control.** 4 GB
  gives ~3.2 GB heap. Don't hand-write `jvm.config`.

---

### OSS-012 — Trino source catalogs + connectivity smoke
**Points:** 3 · **Depends on:** OSS-011

**Acceptance criteria**
- [ ] `postgres`, `sqlserver`, `mongodb` catalogs resolve by network alias.
- [ ] `SHOW SCHEMAS` succeeds in each.
- [ ] Expected table counts visible: 16 / 9 / 13.
- [ ] A smoke script asserts all three, so a dead source fails loudly.

**Watch out**
- SQL Server 2025 + modern JDBC default to `encrypt=true` and will reject the container's self-signed
  cert — use `encrypt=false` for the lab.
- Mongo documents are flat, uniform and scalar-only (fact 8), so sampled schema inference is reliable;
  no hand-written `_schema` entries needed.
- Join on Mongo's `id` (UUID string), **never `_id`** (ObjectId).

---

### OSS-013 — Iceberg namespaces
**Points:** 1 · **Depends on:** OSS-011

**Acceptance criteria**
- [ ] `bronze`, `silver`, `gold`, `dq` exist and are idempotently created.
- [ ] Namespaces are flat; table names carry the source prefix (`pg_`, `mssql_`, `mongo_`, `file_`).

---

### OSS-014 — Lab-appropriate Iceberg maintenance thresholds
**Points:** 1 · **Depends on:** OSS-011

**Acceptance criteria**
- [ ] `iceberg.expire-snapshots.min-retention` and `iceberg.remove-orphan-files.min-retention` lowered.
- [ ] `EXECUTE expire_snapshots(retention_threshold => '0d')` succeeds.
- [ ] A comment states these values are lab-only.

**Watch out**
- Trino's default minimum retention is **7 days** and rejects anything shorter:
  `Retention specified (0.00d) is shorter than the minimum retention configured in the system (7.00d)`.
  Found in the spike; affects the `lake_maintenance` DAG.

---

### OSS-015 — CI tier 1 (no infrastructure)
**Points:** 3 · **Depends on:** OSS-010

**Acceptance criteria**
- [ ] `.github/workflows/ci.yml` job runs on every push, in under ~60s.
- [ ] Runs `docker compose config -q` for all profiles, `ruff`, and `pytest tests/` (unit only).
- [ ] `make test` runs the same set locally.

---

### OSS-016 — CI tier 2 (`core` as service containers)
**Points:** 5 · **Depends on:** OSS-015, OSS-013

**Acceptance criteria**
- [ ] CI job brings up the `core` slice and bootstraps it.
- [ ] Runs `dbt build --empty` and `dbt test --select test_type:unit`.
- [ ] Completes in ~2 min and fails the build on error.

**Watch out**
- `dbt build --empty` limits every `ref`/`source` to zero rows but still executes model SQL against real
  Trino/Iceberg. This is the cheapest way to catch dialect errors, bad columns and broken `ref`s — with
  no generator run and no source data at all. Treat it as the workhorse of CI.

---

### OSS-017 — Protect the working tree
**Points:** 2 · **Depends on:** OSS-010

**This repo's untracked files have been destroyed twice by `git clean -fdx`.** Both times the entire
scaffold and `.venv` were lost.

**Acceptance criteria**
- [ ] `.gitignore` covers `.venv/`, `__pycache__/`, `.env`, `dbt/target/`, `dbt/logs/`,
      `dbt_packages/`, `.pytest_cache/`, `.ruff_cache/`.
- [ ] The scaffold is committed as soon as it exists, not at the end of the phase.
- [ ] The 1095 deleted `.claude/**` paths still staged as `D` are resolved deliberately — either
      committed as a deletion or restored — so `git status` is readable again.
- [ ] CONTRIBUTING or README notes that `git clean -fdx` here destroys `.env` and `.venv`.
