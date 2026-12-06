# Backlog — OSS Lakehouse Lab

Breakdown of [PLAN.md](../PLAN.md) into epics and stories. Epics map **1:1 onto the plan's build
phases**, so `EPIC-04` is the plan's Phase 4 and nothing has to be cross-referenced by hand.

| Epic | Phase | Title | Stories | Points | Blocking? |
|---|---|---|---|---|---|
| [EPIC-00](EPIC-00-spike.md) | 0 | Prove the write paths | 8 | 21 | **yes — blocks all** |
| [EPIC-01](EPIC-01-core-infra.md) | 1 | Core infrastructure & CI harness | 8 | 26 | blocks 02+ |
| [EPIC-02](EPIC-02-bronze.md) | 2 | Bronze ingestion (49 tables) | 11 | 47 | blocks 04 |
| [EPIC-03](EPIC-03-orchestration.md) | 3 | Orchestration (Airflow) | 9 | 37 | — |
| [EPIC-04](EPIC-04-silver.md) | 4 | Silver (conformed) | 11 | 60 | blocks 05 |
| [EPIC-05](EPIC-05-gold-bi.md) | 5 | Gold marts + Superset | 13 | 51 | blocks 06 |
| [EPIC-06](EPIC-06-governance.md) | 6 | Governance & lineage | 8 | 31 | — |
| [EPIC-07](EPIC-07-analyst-agent.md) | 7 | Analyst agent (text-to-SQL) | 9 | 45 | — |
| [EPIC-08](EPIC-08-copilot-agent.md) | 8 | Pipeline copilot agent | 6 | 29 | needs 03, 06 |
| [EPIC-09](EPIC-09-llm-enrichment.md) | 9 | LLM enrichment & classification | 10 | 45 | feeds 05, 08, 10 |
| [EPIC-10](EPIC-10-runbook-rag.md) | 10 | Runbook RAG for debugging | 10 | 50 | feeds 08 |
| | | **Total** | **103** | **442** | |

Story IDs are allocated in blocks of 10 per epic and are unique across the backlog:
`OSS-001`–`008`, `010`–`017`, `020`–`030`, `040`–`048`, `050`–`060`, `070`–`082`, `090`–`097`,
`100`–`108`, `110`–`115`, `120`–`129`, `130`–`139`.

## Dependency order

```
EPIC-00 ──▶ EPIC-01 ──┬─▶ EPIC-02 ──▶ EPIC-04 ──▶ EPIC-05 ──▶ EPIC-06 ──▶ EPIC-08
                      │                 │            │                      ▲  ▲
                      │                 └─▶ EPIC-09 ─┘                      │  │
                      │                         │                           │  │
                      │                         └──▶ EPIC-10 ───────────────┘  │
                      └─────────────▶ EPIC-03 ───────────────────────────────────┘
                                                      EPIC-05 ──▶ EPIC-07 ──▶ EPIC-10
```

EPIC-03 (Airflow) can run in parallel with EPIC-02/04 — the DAGs call work that already exists as
scripts and dbt models, so orchestration is additive rather than on the critical path.

**EPIC-09 adds a fifth namespace, `enrich`, between silver and gold** — written by Airflow's
`@task.llm`, not by dbt (dbt cannot call an LLM). Gold joins it via a dbt `source`, so lineage holds.

**EPIC-10's corpus is already written**: the Phase 0 findings, the 14 critical source facts, and every
"Watch out" block in this backlog. That epic restructures them into retrievable runbooks rather than
inventing content, which is why it is cheap relative to its value.

## Conventions

**Story IDs** are `OSS-NNN`, allocated in blocks of 10 per epic (EPIC-02 owns `OSS-020`–`OSS-029`, and
spills into `OSS-02x` suffixed letters if needed). IDs are never reused.

**Points** are Fibonacci (1/2/3/5/8/13) and measure *uncertainty*, not hours. Anything estimated 13
should be split before being picked up.

**"Watch out" blocks** cite the numbered source facts in
[PLAN.md § Critical source facts](../PLAN.md). These are the traps that have already cost time —
read them before starting a story, not after.

## Definition of Done

A story is done when all of the following hold. The plan makes tests a per-phase deliverable rather
than a final phase, so there is no "testing epic" to defer work into.

- [ ] Acceptance criteria met.
- [ ] Tests from the story's own tier are written and green (see [PLAN.md § Testing strategy](../PLAN.md)).
- [ ] `make test` (tier 1 + 2) still green — no regression in another epic.
- [ ] Any new known-benign data anomaly is documented and set to `warn`, never left as an `error`.
- [ ] Committed. **This repo's working tree has been wiped twice by `git clean`; uncommitted work is
      not done work.** See `OSS-017`.

## Test tiers (from the plan)

| Tier | Needs | Runs |
|---|---|---|
| 1 | nothing | CI every push (seconds) |
| 2 | `compose core` (4 containers) | CI every push (~2 min) |
| 3 | live rcd-corp data | Airflow in-pipeline + nightly |
| 4 | post-load | after each run |

## Scope reminder

**In:** Postgres (16) · SQL Server (9) · MongoDB (13) · CSV (3) · XLSX (2) · Parquet (6) = **49 tables**,
at the `demo` profile.

**Out:** the OTel zone (Loki/Tempo/Prometheus), JSON/JSONL ingestion, `standard`/`loadtest` profiles,
and `stream`-mode operation. Each is listed under *Open items* in the plan; don't let them creep in.
