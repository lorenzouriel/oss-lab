# EPIC-03 — Orchestration (Phase 3)

**Points:** 37 · **Depends on:** EPIC-01 (can run parallel to EPIC-02/04)

## Goal

Airflow 3 drives the pipeline: four bronze DAGs feeding a dbt DAG through assets, plus lake
maintenance. The DAGs orchestrate work that already exists as scripts and models, so this epic is
additive and off the critical path.

---

### OSS-040 — Airflow in the `orchestration` profile
**Points:** 5 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] Airflow 3 (api-server, scheduler, triggerer, worker) + its PG + Redis.
- [ ] DAGs, dbt project and `ingestion/` mounted.
- [ ] Connections for Trino and the three sources provisioned declaratively, not by hand in the UI.
- [ ] `mem_limit` on each service.

**Watch out**
- With Airflow up, the `gov` and `ai` profiles will not also fit in ~7.3 GB. Expect to cycle profiles.

---

### OSS-041 — Bronze DAGs for the three databases
**Points:** 5 · **Depends on:** OSS-040, OSS-021…023

**Acceptance criteria**
- [ ] `bronze_postgres`, `bronze_sqlserver`, `bronze_mongodb`.
- [ ] Each runs its dbt selection and publishes an outlet asset on success.
- [ ] `owner`, `retries`, `tags`, explicit `schedule` set on all.

---

### OSS-042 — Bronze DAG for files
**Points:** 5 · **Depends on:** OSS-040, OSS-024…026

**Acceptance criteria**
- [ ] `bronze_files` runs the pandas loader for CSV, XLSX and Parquet.
- [ ] Executes **inside a container on `rcd-corp_default`**.
- [ ] `rcd-corp/output` mounted **read-only at `/sources`** (not `/output`).
- [ ] Publishes an outlet asset.

**Watch out**
- Must run in-network: Lakekeeper advertises its in-network `BASE_URI`, so a host-run client fails on
  name resolution (EPIC-00 finding).
- The mount is read-only on purpose — this pipeline must never mutate the source project, databases
  included ([ADR 0002](../adr/0002-source-data-provenance.md)).
- **Mount it at `/sources`, never `/output`.** The container path should say what the directory is:
  a set of sources this pipeline reads and must never write. `/output` reads like something this
  pipeline produces, which is exactly backwards and the kind of thing someone later "fixes" by
  removing `:ro`.

---

### OSS-043 — `transform_dbt` DAG
**Points:** 3 · **Depends on:** OSS-041, OSS-042

**Acceptance criteria**
- [ ] Scheduled on the four bronze assets, not a cron.
- [ ] Runs `dbt build` (models **and** tests).
- [ ] Publishes dbt artifacts (`manifest.json`, `catalog.json`, `run_results.json`) to SeaweedFS.
- [ ] Test failures fail the DAG; warnings do not.

**Watch out**
- Artifact publishing is what EPIC-06 consumes for lineage. Don't defer it.

---

### OSS-044 — `lake_maintenance` DAG
**Points:** 3 · **Depends on:** OSS-040, OSS-014

**Acceptance criteria**
- [ ] Runs `optimize`, `expire_snapshots`, `remove_orphan_files` across bronze/silver/gold.
- [ ] Logs file-count before/after so the effect is visible.
- [ ] Scheduled independently of the data pipeline.

**Watch out**
- Needs the lowered retention thresholds from OSS-014, or `expire_snapshots` is rejected outright.

---

### OSS-045 — DAG integrity tests
**Points:** 3 · **Depends on:** OSS-041…044

**Acceptance criteria**
- [ ] `assert dagbag.import_errors == {}`.
- [ ] Every DAG has `owner`, `retries`, `tags`, non-null `schedule`.
- [ ] `dag_id`s unique and prefixed `bronze_`/`transform_`/`catalog_`/`maintenance_`.
- [ ] No cycles, no orphaned tasks.
- [ ] Tier 1 — no containers.

**Watch out**
- Import is `from airflow.dag_processing.dagbag import DagBag` in Airflow 3; it was `airflow.models` in 2.x.

---

### OSS-046 — DAG structure tests
**Points:** 2 · **Depends on:** OSS-045

**Acceptance criteria**
- [ ] `assert_dag_dict_equal({task_id: [downstream...]}, dag)` per DAG, pinning the graph.

---

### OSS-047 — Asset-wiring + connection allowlist tests
**Points:** 3 · **Depends on:** OSS-045

**Acceptance criteria**
- [ ] Asserts each `bronze_*` outlet asset appears in `transform_dbt`'s schedule.
- [ ] Scans DAGs for `conn_id` usage and asserts each is in a declared allowlist.

**Watch out**
- Asset wiring is **the most likely thing to break silently and the least likely to be noticed** — a
  broken outlet just means the dbt DAG quietly never fires. This test is the highest-value one in the epic.
- A missing connection should fail in CI, not at 3am.

---

### OSS-048 — `make smoke` (real DAG execution)
**Points:** 8 · **Depends on:** OSS-041…044

**Acceptance criteria**
- [ ] Executes each DAG end-to-end against live `demo` data, inside the Airflow container.
- [ ] Tier 3 — not part of tier-1 CI.
- [ ] Reports per-DAG pass/fail.

**Watch out**
- **`dag.test()` cannot run in bare pytest for an in-memory DAG.** It needs an initialised metadata DB
  (`airflow db migrate`) and the DAG present in a configured bundle, else it fails with
  `Cannot create DagRun ... because the dag is not serialized`. Hence "inside the container".
