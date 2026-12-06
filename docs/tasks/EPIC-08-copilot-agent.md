# EPIC-08 — Pipeline copilot agent (Phase 8)

**Points:** 29 · **Depends on:** EPIC-03, EPIC-06, EPIC-07 (reuses its Langfuse project)

## Goal

A second LangGraph graph that operates the platform rather than querying it: it reads a failure, locates
the responsible model, proposes a patch, proves the patch compiles, and opens a PR.

## Graph

```
read_failure → locate_model → diagnose → propose_patch → dry_run → open_PR
 (Airflow /    (repo +                                   (dbt compile
  run_results)  manifest.json)                            + --empty)
```

**Scope discipline:** this agent proposes, a human merges. It never writes to the lake and never merges
its own PR.

---

### OSS-110 — Failure ingestion
**Points:** 5 · **Depends on:** EPIC-03

**Acceptance criteria**
- [ ] Reads failed task logs from Airflow and failed test/model results from `run_results.json`.
- [ ] Normalises both into one failure record: what failed, where, with what error.
- [ ] Distinguishes a **model error** from a **test failure** from an **infrastructure error** — the
      three need completely different responses.

**Watch out**
- Must distinguish `warn` from `error`. The benign anomalies from OSS-057 warn on every single run, and
  an agent that "fixes" them would quietly destroy the triage work that makes the suite trustworthy.

---

### OSS-111 — Model location via manifest
**Points:** 3 · **Depends on:** OSS-110, OSS-093

**Acceptance criteria**
- [ ] Maps a failure to its model file path using `manifest.json`.
- [ ] Reports upstream/downstream models so blast radius is visible before any patch.

---

### OSS-112 — Diagnose + propose patch
**Points:** 8 · **Depends on:** OSS-111

**Acceptance criteria**
- [ ] Produces a unified diff against dbt SQL or YAML.
- [ ] States a reason tied to the actual error, not a generic guess.
- [ ] Declines to patch when the cause is infrastructure rather than code.
- [ ] Never edits anything outside `dbt/`.

**Watch out**
- The tempting wrong fix for most failures here is "relax the test". Patches that weaken a
  `relationships` or uniqueness test must be refused outright — those tests are the only integrity
  guarantee in the platform (fact 3).

---

### OSS-113 — Dry-run gate
**Points:** 5 · **Depends on:** OSS-112

No patch is proposed without proof it at least builds.

**Acceptance criteria**
- [ ] Runs `dbt compile` plus `dbt build --empty --select <model>+` on the patched tree.
- [ ] A patch that fails the dry run is discarded, with the failure reported.
- [ ] Runs against a scratch copy, never the working tree.

**Watch out**
- `--empty` executes real SQL against Trino with zero rows, so it validates dialect and `ref`s without
  touching data — exactly the right gate for an agent-authored change.

---

### OSS-114 — PR creation
**Points:** 3 · **Depends on:** OSS-113

**Acceptance criteria**
- [ ] Opens a PR on a branch, never commits to `main`.
- [ ] Body contains the failure, the diagnosis, the diff and the dry-run output.
- [ ] Labelled as agent-authored.
- [ ] **Never merges**, and has no permission to.

---

### OSS-115 — Copilot test suite
**Points:** 5 · **Depends on:** OSS-110…114

**Acceptance criteria**
- [ ] Fixture failures (model error, test failure, infra error) each route correctly.
- [ ] A patch weakening an integrity test is refused — asserted explicitly.
- [ ] A patch failing the dry run is discarded.
- [ ] A benign `warn` does not trigger a patch attempt.
- [ ] LLM mocked; tier 1.
