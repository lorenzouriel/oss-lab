# EPIC-09 — LLM enrichment & classification (Phase 9)

**Points:** 45 · **Depends on:** EPIC-03 (Airflow), EPIC-04 (silver) · **Feeds:** EPIC-05, EPIC-08, EPIC-10

## Goal

Introduce an `enrich` namespace between silver and gold, written by Airflow's first-party `@task.llm`,
carrying LLM-derived labels that gold joins and the copilot agent consumes.

## Provider

`apache-airflow-providers-common-ai` — **first-party**, built on pydantic-ai. Not the third-party
Astronomer `airflow-ai-sdk`. Gives `@task.llm`, `@task.llm_branch` and `@task.agent`.

```python
@task.llm(
    llm_conn_id="pydanticai_default",
    system_prompt="Classify the support ticket category from its subject line.",
    output_type=Literal["billing", "shipping", "product", "account", "technical", "other"],
)
def classify_subject(subject: str) -> str:   # returns the PROMPT, not the answer
    return f"Classify this ticket subject:\n{subject.strip()}"
```

The decorated function **returns the prompt string**; the decorator makes the call. `output_type` takes a
`Literal` for classification or a Pydantic model for structured extraction.

## Why `enrich` is its own namespace

Silver must stay deterministic and reproducible; LLM output is neither. Gold is aggregation. So
enrichment gets its own layer, and dbt — which cannot call an LLM — declares `enrich.*` as a **source**
so lineage still flows to gold.

## The corpus constraint — read this first

**Every free-text field in rcd-corp is templated from the label it would be classified against, or is
constant:**

| Field | Actual generator value |
|---|---|
| `ticket_messages.body` | `f"Message {i} regarding ticket {ticket['category']}."` |
| `social_comments.body` | one of three strings chosen *by* `sentiment` |
| `reviews.body` | `"Loved it!" if rating >= 4 else "Not what I expected."` |
| `social_dms.body` | `"Hello, I need help with my order."` (constant) |
| `community_forum_posts.body` | `"This is a forum post body."` (constant, all 200 rows) |

So **sentiment and topic classification here are circular or degenerate** — do not build them. The two
scenarios below work around that honestly.

---

### OSS-120 — Install the provider + LLM connection
**Points:** 3 · **Depends on:** EPIC-03

**Acceptance criteria**
- [ ] `apache-airflow-providers-common-ai` pinned in the Airflow image.
- [ ] LLM connection provisioned **declaratively**, never by hand in the UI.
- [ ] API key read from env, never committed; `.env.example` documents the variable.
- [ ] A trivial `@task.llm` DAG succeeds end-to-end.
- [ ] A per-DAG spend ceiling is configured, and exceeding it fails the task.

**Watch out**
- Put the cost ceiling in before the first mapped task. A `.expand()` over a few thousand tickets is the
  obvious way to spend real money by accident on a `demo`-scale lab.

---

### OSS-121 — `enrich` namespace + content-hash cache contract
**Points:** 5 · **Depends on:** OSS-120, EPIC-04

The contract every enrichment obeys. Build it before any classifier.

**Acceptance criteria**
- [ ] `enrich` namespace created alongside `bronze`/`silver`/`gold`/`dq`.
- [ ] Every enrichment table carries `_input_hash`, `_model_id`, `_prompt_version`, `_classified_at`.
- [ ] `_input_hash` is a deterministic hash of the exact text sent to the model.
- [ ] A row whose `_input_hash` already exists is **never re-classified**.
- [ ] Re-running the DAG with no new data makes **zero** LLM calls — asserted by a test.
- [ ] One shared helper, not one per classifier.

**Watch out**
- Without the hash cache, every `dbt build` re-bills the model **and** labels drift between runs for the
  same row, which makes gold non-reproducible. This story is the whole reason the layer is safe.
- Hash the *prompt input*, not the source row — a prompt-template change must invalidate the cache, which
  is what `_prompt_version` is for.

---

### OSS-122 — Scenario 1: ticket subject → category classifier
**Points:** 8 · **Depends on:** OSS-121

**Acceptance criteria**
- [ ] `enrich_classify` DAG reads `silver` tickets and maps over them with `.expand()`.
- [ ] `@task.llm` with `output_type=Literal[...]` over the real `TICKET_CATEGORIES` values.
- [ ] The LLM sees **only `subject`** — never the stored `category`.
- [ ] Batched/chunked so one run is bounded and resumable.
- [ ] Writes to `enrich.ticket_category_predicted`.

**Watch out**
- `tickets.subject` is drawn by a **separate `weighted_choice` call** from `tickets.category`, so the two
  genuinely disagree on many rows. That disagreement is the signal — it is not a bug to fix.
- Leaking `category` into the prompt makes the whole metric meaningless. Assert the prompt doesn't
  contain it.
- Pydantic `output_type` classes **must be defined at module scope** or XCom deserialization fails.

---

### OSS-123 — Join into gold as a misroute metric
**Points:** 5 · **Depends on:** OSS-122

**Acceptance criteria**
- [ ] `enrich.*` declared as a dbt **source**, so lineage reaches gold.
- [ ] A `misrouted` flag where predicted ≠ stored category.
- [ ] Misroute rate surfaced in `customer_360` and `crisis_impact`.
- [ ] Tickets with no prediction yet are handled explicitly, not silently dropped.

**Watch out**
- Gold must not break when enrichment lags. Left-join and label the unclassified bucket; an inner join
  would silently shrink the mart.

---

### OSS-124 — Accuracy test against regex ground truth
**Points:** 3 · **Depends on:** OSS-122

This corpus gives something rare: **a real accuracy test for an LLM task.**

**Acceptance criteria**
- [ ] A regex extracts the category word from `subject` as ground truth.
- [ ] Asserts LLM agreement with ground truth ≥ 95%.
- [ ] Failure reports the disagreeing subjects, not just a percentage.

**Watch out**
- Because the subject literally contains a category word, a regex would do this job. That is
  **deliberate**: keeping the classification trivially easy means a failure indicates wiring or prompt
  regression, not model quality. Don't "improve" the task into something untestable.

---

### OSS-125 — Envelope tests for LLM output
**Points:** 5 · **Depends on:** OSS-121, OSS-122

You cannot unit-test a specific LLM answer, so test the envelope.

**Acceptance criteria**
- [ ] Every label ∈ the declared `Literal` set; anything else fails.
- [ ] No nulls in the label column.
- [ ] Coverage ≥ threshold of eligible silver rows.
- [ ] Cache-hit rate asserted on a no-op re-run (0 calls).
- [ ] Cost and latency per run bounded.
- [ ] Tier 1 tests mock the model; no network calls in CI.

---

### OSS-126 — Scenario 2: failure-triage classifier
**Points:** 8 · **Depends on:** OSS-120, EPIC-03

The genuinely non-circular LLM task — real error strings are real free text.

**Acceptance criteria**
- [ ] Classifies dbt/Airflow failure text into
      `schema_drift | fk_violation | infra | benign_warn | unknown`.
- [ ] Reads from the same normalized failure record EPIC-08 consumes (`OSS-110`).
- [ ] Writes to `enrich.failure_classification` with full provenance.
- [ ] Output feeds runbook retrieval as a metadata filter (`OSS-136`).

**Watch out**
- **`benign_warn` is the most important class.** The known-benign anomalies warn on every run; if they
  are not classified as benign, the copilot will try to "fix" them and destroy the severity triage from
  `OSS-057`.

---

### OSS-127 — `@task.llm_branch` remediation routing
**Points:** 5 · **Depends on:** OSS-126

**Acceptance criteria**
- [ ] `@task.llm_branch` routes a failure to: retry / notify / hand to copilot / ignore-benign.
- [ ] Downstream branch task ids are discovered from DAG topology.
- [ ] `benign_warn` always routes to ignore — asserted by a test.
- [ ] A structure test pins the branch set so a renamed task fails in CI.

**Watch out**
- `@task.llm_branch` picks from **downstream tasks in the DAG**, so renaming a task silently changes the
  decision space. Pin it with a structure test.
- Never let the model choose a branch that mutates data. Branches propose; humans and `OSS-114` dispose.

---

### OSS-128 — Langfuse tracing for Airflow LLM tasks
**Points:** 3 · **Depends on:** OSS-120, OSS-100

**Acceptance criteria**
- [ ] Every `@task.llm` call produces a Langfuse trace tagged with `dag_id`, `task_id`, `run_id`.
- [ ] Token counts and cost visible per DAG run.
- [ ] Shares the project used by EPIC-07/08, so pipeline and agent spend sit side by side.

---

### OSS-129 — Document the determinism trade-off
**Points:** 2 · **Depends on:** OSS-121…126

**Acceptance criteria**
- [ ] A short doc states which tables are non-deterministic and why that is contained.
- [ ] Explains the hash cache, prompt versioning and how to force re-classification deliberately.
- [ ] Records the corpus-circularity finding, so nobody later "adds sentiment analysis".
- [ ] Feeds the Phase 10 runbook corpus.
