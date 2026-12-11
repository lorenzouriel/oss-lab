# EPIC-10 — Runbook RAG for debugging (Phase 10)

**Points:** 50 · **Depends on:** EPIC-07 (Langfuse, agent), EPIC-09 (failure classification)
**Feeds:** EPIC-08 (copilot)

## Goal

A corpus of operational runbooks for debugging this platform, embedded into a vector store and retrieved
by both agents — so "how do I debug this" stops being tribal knowledge held in one person's head.

## The corpus already exists in prose

This is why the epic is cheap and worth doing. The content is already written:

- `docs/PLAN.md § Findings from a partial spike run` — the infrastructure traps, with exact error strings.
- `docs/PLAN.md § Critical source facts` — the 14 data traps.
- Every **"Watch out"** block across `EPIC-00`–`EPIC-09`.

Phase 10 **restructures** that into retrievable documents. It does not invent new content.

## Retrieval is hybrid, not pure vector

EPIC-09's failure classification supplies `component` and `category` as **metadata filters** alongside
the vector search. Filtering first is what makes retrieval land on the right runbook rather than the most
lexically similar one — the difference between "Trino rejected a retention threshold" and "Trino"
matching every Trino document in the corpus.

## Runbook format

```markdown
---
id: RB-012
title: Trino cannot read a table PyIceberg committed
component: seaweedfs       # seaweedfs|lakekeeper|trino|pyiceberg|dbt|airflow|openmetadata|superset|langfuse|data
severity: blocker
symptoms:
  - "Error processing metadata for table"
  - "Negative size passed to PyBytes_FromStringAndSize"
---
## Symptom
## Root cause
## Fix
## Verify
## Related
```

`symptoms` holds **exact error strings**, because retrieval is driven by real log text, not prose.

---

### OSS-130 — Runbook format + front-matter schema + lint
**Points:** 3 · **Depends on:** —

**Acceptance criteria**
- [ ] `docs/runbooks/` with the template above and a JSON-schema for front-matter.
- [ ] A tier-1 test asserts every runbook parses, has a unique `id`, a known `component`, and non-empty
      `symptoms`.
- [ ] All five body sections present in every file.

**Watch out**
- Lint the schema from the start. A corpus that drifts in structure degrades chunking quality silently,
  and the symptom is "the RAG got worse" with no obvious cause.

---

### OSS-131 — Infrastructure runbooks
**Points:** 8 · **Depends on:** OSS-130

Source: the Phase 0 findings. These are already-paid-for debugging.

**Acceptance criteria**
- [ ] SeaweedFS: `-ip.bind=0.0.0.0` missing → every `localhost` probe refused; health-probe the master
      not S3 (S3 returns 403 until signed, and `wget --spider` treats 403 as failure).
- [ ] Lakekeeper: `migrate` vs `serve` are separate invocations; one-time
      `POST /management/v1/bootstrap` (400/409 = already done).
- [ ] Lakekeeper: `sts-enabled: true` fails warehouse creation — SeaweedFS has no STS.
- [ ] SeaweedFS < 4.x: `aws-chunked` uploads stored with HTTP chunk framing intact — manifest Avro
      begins `706\r` not `Obj\x01`. Trino says `Error processing metadata for table` while
      `$snapshots` still reads. Upgrade SeaweedFS.
- [ ] Lakekeeper: `remote-signing-enabled: true` forces `FsspecFileIO` on clients → `No module named
      's3fs'` → set it `false`.
- [ ] PyIceberg 0.12: `tbl.scan().to_arrow()` raises
      `Negative size passed to PyBytes_FromStringAndSize` on Lakekeeper's gzip manifest list → verify
      via the snapshot summary and read back through Trino.
- [ ] Lakekeeper: host-run clients die on name resolution because `BASE_URI` is advertised in
      `/v1/config` → run in-network.
- [ ] Trino: `Retention specified (0.00d) is shorter than the minimum...` → lower min-retention.
- [ ] SQL Server: self-signed cert rejection → `encrypt=false`.
- [ ] RAM exhaustion: `gov` and `ai` profiles cannot coexist; cycle profiles.

---

### OSS-132 — Data-trap runbooks
**Points:** 8 · **Depends on:** OSS-130

Source: the 14 critical source facts. **The highest-value runbooks in the corpus**, because these are the
failures that look like bugs and are not.

**Acceptance criteria**
- [ ] Inflated Parquet row counts → stale `stream_*.parquet`; cleanup is an rcd-corp operation.
- [ ] Duplicate facts with distinct UUIDs → `stream` re-emits a 60-day window; dedup on business keys.
- [ ] Wrong currency totals → never invert an FX rate; rates are not triangular-consistent.
- [ ] XLSX type drift → read-modify-rewrite accumulates `float64`/`datetime64` into the file.
- [ ] Orphan FK on a trap column → the 7 pseudo-FKs that join to nothing.
- [ ] `source freshness` permanently stale → key on `_ingested_at`, not a business timestamp.
- [ ] **A "benign anomaly" runbook** enumerating every known-benign warn and why it is expected.
- [ ] Each runbook states plainly whether the condition is a **bug or expected**.

**Watch out**
- The benign-anomaly runbook is what `OSS-137` makes the copilot consult before patching. Without it, an
  agent will "fix" a warn and destroy the triage from `OSS-057`.

---

### OSS-133 — Pipeline & platform runbooks
**Points:** 5 · **Depends on:** OSS-130

**Acceptance criteria**
- [ ] `transform_dbt` never fires → broken bronze outlet asset wiring.
- [ ] `dag.test()` fails with `not serialized` → needs a migrated DB and a DAG in a bundle.
- [ ] `dbt build --empty` passes but real build fails → data-dependent, not SQL.
- [ ] OpenMetadata lineage gap at bronze → file-bronze is the deliberate manual stitch.
- [ ] Superset cannot see gold → read-only user scope or connection catalog.
- [ ] LLM task re-billing on every run → hash cache miss / prompt version bump.

---

### OSS-134 — pgvector in the `ai` profile
**Points:** 3 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] Postgres + `pgvector`, `mem_limit` ~256 MB, in the `ai` profile.
- [ ] Schema with an HNSW index, created by migration not by hand.
- [ ] Dimension pinned to the chosen embedding model and recorded.

**Watch out**
- Changing embedding model changes dimension and invalidates the whole table. Record the model id
  alongside the vectors so a swap is detectable rather than mysterious.
- *Alternative worth knowing:* embeddings as an Iceberg table with brute-force cosine in Trino adds zero
  containers and inherits lineage/dbt tests/OpenMetadata. At a few hundred chunks both perform fine — the
  choice is about what you want to exercise, not performance.

---

### OSS-135 — `catalog_runbooks` ingestion DAG
**Points:** 5 · **Depends on:** OSS-134, OSS-130

**Acceptance criteria**
- [ ] Chunks runbooks section-aware (never splits mid-section).
- [ ] Each chunk keeps `id`, `component`, `severity`, `symptoms` as queryable metadata.
- [ ] Upsert **keyed by content hash** — unchanged runbooks are not re-embedded.
- [ ] A no-op re-run performs zero embedding calls, asserted by a test.
- [ ] Deleting a runbook removes its chunks.

**Watch out**
- Section-aware chunking matters here: a chunk that straddles "Root cause" and "Fix" retrieves as neither.
- `symptoms` must stay queryable as metadata, not just embedded — exact error-string matching is the
  strongest retrieval signal available.

---

### OSS-136 — Hybrid retrieval tool
**Points:** 5 · **Depends on:** OSS-135, OSS-126

**Acceptance criteria**
- [ ] Given failure text (+ optional `component`/`category`), returns ranked chunks with runbook ids.
- [ ] Metadata filter applied **before** vector search.
- [ ] Exact-substring match on `symptoms` boosts a result to the top.
- [ ] Returns an explicit empty result rather than low-confidence noise.
- [ ] Degrades to metadata-only search if the embedding service is unavailable.

**Watch out**
- The exact-match boost is what makes a known error string hit its runbook deterministically. Pure vector
  similarity on short error strings is unreliable.

---

### OSS-137 — Wire into the copilot graph
**Points:** 5 · **Depends on:** OSS-136, EPIC-08

```
read_failure → classify_failure → retrieve_runbook → diagnose → propose_patch → dry_run → open_PR
   (OSS-110)      (OSS-126)          (OSS-136)
```

**Acceptance criteria**
- [ ] `retrieve_runbook` inserted between `read_failure` and `diagnose`.
- [ ] `diagnose` cites the runbook ids it used; the PR body includes them.
- [ ] A `benign_warn` classification **short-circuits before `propose_patch`** — no patch attempted.
- [ ] Empty retrieval degrades to the existing behaviour instead of blocking.
- [ ] Test asserts the benign short-circuit fires.

**Watch out**
- The short-circuit is the safety property of this story. Benign anomalies warn on **every** run, so
  without it the copilot will open patches forever against expected behaviour.

---

### OSS-138 — Wire into the analyst agent
**Points:** 3 · **Depends on:** OSS-136, EPIC-07

Turns "why does this number look wrong" into an answerable question.

**Acceptance criteria**
- [ ] The analyst can answer data-explanation questions from runbooks (e.g. "why are Parquet counts
      higher than expected", "why is attendance only 500 employees").
- [ ] Answers cite runbook ids.
- [ ] Runbook retrieval never substitutes for a SQL answer when the question is a data question —
      intent classification decides.

**Watch out**
- This is how the benign-anomaly decisions from `OSS-057` become discoverable instead of tribal.

---

### OSS-139 — RAG eval set + citation guardrails
**Points:** 5 · **Depends on:** OSS-136…138

**Acceptance criteria**
- [ ] ≥20 pairs of real failure text → expected runbook id, in Langfuse.
- [ ] Scored on **retrieval** (hit@k) separately from generation quality.
- [ ] Includes negatives: text with no matching runbook must return empty, not a nearest guess.
- [ ] A guardrail test asserts no answer cites a runbook id that does not exist.
- [ ] Scores comparable across embedding-model and prompt versions.

**Watch out**
- Score retrieval separately. A good answer from the wrong runbook is a failure that end-to-end
  generation metrics will happily hide.
- Fabricated runbook ids are the characteristic hallucination here; test for them explicitly.
