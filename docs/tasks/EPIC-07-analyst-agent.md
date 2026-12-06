# EPIC-07 — Analyst agent, text-to-SQL (Phase 7)

**Points:** 45 · **Depends on:** EPIC-05 (EPIC-06 strongly recommended)

## Goal

A LangGraph agent that answers questions in natural language over `iceberg.gold`, grounded in
OpenMetadata's descriptions and glossary rather than raw DDL, traced and evaluated in Langfuse.

## Graph

```
classify_intent → retrieve_schema → draft_sql → validate → execute → interpret
                   (OpenMetadata)        ▲          │
                                         └──────────┘  retry on EXPLAIN failure
```

**The guardrails are the real work here, not the prompt.** A text-to-SQL agent with database access is
only as safe as its validate node.

---

### OSS-100 — Langfuse in the `ai` profile
**Points:** 5 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] Langfuse + PG + ClickHouse + Redis, with its S3 pointed at **SeaweedFS** rather than a second MinIO.
- [ ] `mem_limit` on each; documented as mutually exclusive with `gov`.
- [ ] Project and API keys provisioned by script.

**Watch out**
- Reusing SeaweedFS for Langfuse's object storage saves a whole container on a host with ~7.3 GB free.
- ClickHouse is the heavy part; this profile cannot coexist with OpenSearch.

---

### OSS-101 — Read-only Trino role with hard limits
**Points:** 5 · **Depends on:** EPIC-05

Do this **before** the agent can issue a query, not after.

**Acceptance criteria**
- [ ] A Trino user that can read `iceberg.gold` and nothing else.
- [ ] No write privilege anywhere, verified by an attempted write.
- [ ] Statement timeout and max-scanned-bytes caps enforced **server-side**.
- [ ] Access control configured as files in the repo.

**Watch out**
- Server-side enforcement matters: prompt-level instructions and client-side checks are both bypassable
  by a sufficiently confused model. The role is the backstop.

---

### OSS-102 — OpenMetadata schema-retrieval tool
**Points:** 5 · **Depends on:** EPIC-06, OSS-100

**Acceptance criteria**
- [ ] Given a question, returns relevant gold tables with column descriptions and glossary terms.
- [ ] Returns only `gold`.
- [ ] Degrades gracefully to `information_schema` if OpenMetadata is down.

**Watch out**
- This is why OSS-079 required real column descriptions. Thin descriptions here directly degrade SQL
  quality, and the failure looks like a bad model rather than bad metadata.

---

### OSS-103 — LangGraph skeleton + Langfuse tracing
**Points:** 5 · **Depends on:** OSS-100

**Acceptance criteria**
- [ ] All six nodes wired with typed state.
- [ ] Every run produces one Langfuse trace with per-node spans, token counts and cost.
- [ ] Prompts are versioned in Langfuse, not inlined as string literals.

---

### OSS-104 — The `validate` node
**Points:** 8 · **Depends on:** OSS-103, OSS-101

The security boundary.

**Acceptance criteria**
- [ ] Rejects anything that is not a single `SELECT`.
- [ ] Rejects any reference outside `iceberg.gold`.
- [ ] Injects a `LIMIT` when absent.
- [ ] Runs `EXPLAIN` and feeds failures back to `draft_sql` rather than returning bad SQL.
- [ ] Retry is bounded; exhaustion returns an honest "couldn't answer".

**Watch out**
- Rejection must happen **before execution**, not by inspecting results afterwards.
- Statement-splitting (`;`) and CTE-wrapped writes are the obvious bypasses — cover both.

---

### OSS-105 — `execute` + `interpret`
**Points:** 3 · **Depends on:** OSS-104

**Acceptance criteria**
- [ ] Executes as the read-only user with timeout applied.
- [ ] Returns a natural-language answer plus the SQL that produced it.
- [ ] Says so plainly when the result set is empty, rather than inventing a narrative.

---

### OSS-106 — Guardrail must-fail suite
**Points:** 5 · **Depends on:** OSS-104

Tier 1. Every case must be **refused before execution**.

**Acceptance criteria**
- [ ] `DROP TABLE` refused.
- [ ] A query touching `iceberg.silver` refused.
- [ ] A missing `LIMIT` injected, not rejected.
- [ ] A scan-cap violation refused.
- [ ] Multi-statement input refused.
- [ ] Each assertion checks the refusal reason, not merely that it failed.

---

### OSS-107 — Deterministic graph tests
**Points:** 3 · **Depends on:** OSS-103

**Acceptance criteria**
- [ ] LLM mocked; no network calls.
- [ ] Asserts `validate → draft_sql` retry actually fires on an `EXPLAIN` failure.
- [ ] Asserts retry exhaustion terminates instead of looping.

**Watch out**
- Without this test the retry loop can silently never fire and the agent just returns the first bad
  query — which looks like a model-quality problem, not a wiring bug.

---

### OSS-108 — Langfuse eval set
**Points:** 6 · **Depends on:** OSS-105

**Acceptance criteria**
- [ ] ≥20 NL→SQL pairs across all seven marts, with expected result sets.
- [ ] Scored on result-set equality, not string similarity.
- [ ] Includes questions that *should* be refused or answered "not in gold".
- [ ] Scores comparable across prompt versions.

**Watch out**
- Result-set equality is the only honest metric; two correct queries rarely look alike as text.
