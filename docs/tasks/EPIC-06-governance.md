# EPIC-06 — Governance & lineage (Phase 6)

**Points:** 31 · **Depends on:** EPIC-05

## Goal

One unbroken, column-level lineage graph from a source column to a Superset chart, with dbt test
results shown beside it.

## The distinction that matters

**OpenMetadata is not the Iceberg catalog.** Lakekeeper is the runtime catalog that engines commit
metadata to; OpenMetadata is governance, discovery and lineage. They are not substitutes, and assuming
one covers the other is the most common way this stack gets mis-designed.

---

### OSS-090 — OpenMetadata in the `gov` profile
**Points:** 8 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] OpenMetadata server + its PG + OpenSearch + the ingestion container.
- [ ] `mem_limit` on each; documented as mutually exclusive with the `ai` profile.
- [ ] UI reachable; admin login scripted.

**Watch out**
- **This is the heaviest profile.** OpenSearch alone wants ~2 GB, and the host has ~7.3 GB free. It
  cannot be up at the same time as Airflow *and* Langfuse. Expect to cycle profiles rather than run
  everything.

---

### OSS-091 — Ingest the three source databases
**Points:** 3 · **Depends on:** OSS-090

**Acceptance criteria**
- [ ] Postgres, SQL Server and MongoDB connectors configured as YAML in the repo.
- [ ] 16 / 9 / 13 tables discovered.

**Watch out**
- Ingest sources **before** Trino and dbt, or lineage has nothing upstream to attach to. Order matters
  in this epic.

---

### OSS-092 — Ingest Trino (the lakehouse tables)
**Points:** 3 · **Depends on:** OSS-091

**Acceptance criteria**
- [ ] All `bronze`/`silver`/`gold`/`dq` Iceberg tables discovered through the Trino connector.

---

### OSS-093 — Ingest dbt artifacts
**Points:** 5 · **Depends on:** OSS-092, OSS-043

Where the real lineage comes from.

**Acceptance criteria**
- [ ] Reads `manifest.json`, `catalog.json`, `run_results.json` from SeaweedFS.
- [ ] Model-to-model lineage appears for bronze → silver → gold.
- [ ] **Column-level** lineage resolves.

**Watch out**
- This is why bronze for the three databases was built as dbt models rather than raw SQL — raw SQL would
  leave a lineage gap exactly at bronze.
- Requires OSS-043 to be publishing artifacts already.

---

### OSS-094 — Ingest Superset
**Points:** 2 · **Depends on:** OSS-092, OSS-082

**Acceptance criteria**
- [ ] Seven dashboards discovered and linked to their gold tables.

---

### OSS-095 — Stitch file-bronze lineage
**Points:** 3 · **Depends on:** OSS-093

File-bronze is written by pandas/PyIceberg outside dbt, so it is the one manual stitch in the graph.

**Acceptance criteria**
- [ ] The 11 file-derived bronze tables show an upstream edge to their source file.
- [ ] The stitch is scripted/declarative, not hand-clicked in the UI.

---

### OSS-096 — Surface dbt test results as data quality
**Points:** 5 · **Depends on:** OSS-093

**Acceptance criteria**
- [ ] `store_failures` output in the `dq` schema is ingested as data-quality results.
- [ ] Failing rows are queryable in Trino and chartable in Superset.
- [ ] Warn-level results are visibly distinct from errors.

**Watch out**
- The warn/error distinction from OSS-057 has to survive into this view, or the benign anomalies will
  look like real quality failures to anyone browsing the catalog — which defeats the whole point of
  triaging them.

---

### OSS-097 — End-to-end lineage verification
**Points:** 2 · **Depends on:** OSS-091…096

The epic's acceptance test.

**Acceptance criteria**
- [ ] `customers.id` in Postgres traces through bronze → silver → gold → a Superset chart in the UI.
- [ ] dbt test results appear alongside that graph.
- [ ] The trace is captured in `docs/` as evidence.
