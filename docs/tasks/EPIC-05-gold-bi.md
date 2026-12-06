# EPIC-05 — Gold marts + Superset (Phase 5)

**Points:** 50 · **Depends on:** EPIC-04 · **Blocks:** EPIC-06

## Goal

Seven business-facing marts in `iceberg.gold`, everything normalised to BRL, each surfaced as a
Superset dashboard reading through Trino.

`ops_mart` from the original rcd-corp design is **dropped** — it needs the out-of-scope OTel zone.

---

### OSS-070 — `sales_mart`
**Points:** 5 · **Depends on:** EPIC-04

Revenue / AOV / order counts by day, store and region.

**Acceptance criteria**
- [ ] Grain documented and tested unique.
- [ ] Reconciles to silver facts (OSS-077).

---

### OSS-071 — `customer_360`
**Points:** 8 · **Depends on:** EPIC-04

Orders + tickets + social sentiment + campaigns per customer. The widest cross-store join in the
project — it spans all four source systems.

**Acceptance criteria**
- [ ] One row per customer; `unique` + `not_null` on the key.
- [ ] Customers with no activity still appear, with zeros not nulls.

**Watch out**
- `web_sessions.customer_id` is 30% null, so session-derived metrics cannot be attributed for every
  customer. Decide and document whether those roll into an "unattributed" bucket.

---

### OSS-072 — `finance_mart`
**Points:** 5 · **Depends on:** EPIC-04

P&L-style rollups plus budget vs. actual.

**Watch out**
- `budgets` has **no date column** — grain is `(year, quarter)` and `demo` only contains 2025 (fact 13).
  Budget-vs-actual must aggregate actuals to quarter, not join on a date.
- `expenses.department` has 6 values and is **not joinable** to `employees.department`'s 13 (fact 14).

---

### OSS-073 — `supply_chain_mart`
**Points:** 5 · **Depends on:** EPIC-04

Inventory turns, fulfilment SLAs, PO cycle time.

**Watch out**
- `inventory_snapshots` is **weekly**, not daily (every 7th day). Don't compute daily turns from it.

---

### OSS-074 — `marketing_mart`
**Points:** 5 · **Depends on:** EPIC-04

Funnel, CAC and ROI by campaign.

**Watch out**
- Campaign spend comes from `social_ad_spend` (XLSX), which has **no revenue column** — ROI must join
  revenue from sales, not read it from the spend sheet.
- `social_ad_spend.ad_set_id` is redrawn per row and is **not** a usable grouping key.

---

### OSS-075 — `hr_mart`
**Points:** 3 · **Depends on:** EPIC-04

Headcount, attrition, engagement trends.

**Watch out**
- Attendance covers only 500 sampled employees, so attendance-derived rates are **not** company-wide.
  Label the measure accordingly rather than implying full coverage.

---

### OSS-076 — `crisis_impact`
**Points:** 5 · **Depends on:** EPIC-04

Cross-domain view of the generator's crisis mechanism.

**Acceptance criteria**
- [ ] Shows ticket/call volume spikes and sentiment drops on crisis days.

**Watch out**
- **The crisis shows up in `sentiment` and in ticket/call volume, *not* in the `created_at`
  distribution.** Looking for a timestamp clustering effect will find nothing.

---

### OSS-077 — Gold ↔ silver reconciliation test
**Points:** 3 · **Depends on:** OSS-070…076

**Acceptance criteria**
- [ ] Singular test asserting mart revenue equals the sum of silver facts.
- [ ] `error` severity — a mismatch here is always a real bug.

---

### OSS-078 — Single-currency assertion
**Points:** 2 · **Depends on:** OSS-070…076

**Acceptance criteria**
- [ ] A test asserts every monetary column in gold is BRL.
- [ ] No raw source-currency column leaks into a mart.

---

### OSS-079 — Contracts on gold marts
**Points:** 3 · **Depends on:** OSS-070…076

**Acceptance criteria**
- [ ] `enforced: true` on all seven marts.
- [ ] Every column has a description — these feed OpenMetadata and the agent's grounding.

**Watch out**
- Column descriptions aren't documentation hygiene here; EPIC-07's agent retrieves them instead of raw
  DDL. Thin descriptions directly degrade text-to-SQL quality.

---

### OSS-080 — Superset in the `bi` profile
**Points:** 5 · **Depends on:** EPIC-01

**Acceptance criteria**
- [ ] Superset + its metadata PG + Redis, with `mem_limit` on each.
- [ ] Admin bootstrap and DB migration are scripted, not manual.
- [ ] Reachable on a documented port.

---

### OSS-081 — Superset → Trino connection
**Points:** 2 · **Depends on:** OSS-080

**Acceptance criteria**
- [ ] A `trino://` connection scoped to `iceberg.gold`.
- [ ] Uses a **read-only** Trino user, not an admin one.
- [ ] Test connection passes; `gold` tables are listable.

---

### OSS-082 — One dashboard per mart
**Points:** 5 · **Depends on:** OSS-081, OSS-070…076

**Acceptance criteria**
- [ ] Seven dashboards, each rendering real `demo` data.
- [ ] Exported as YAML into the repo so they are reproducible, not click-built-and-lost.

**Watch out**
- Export them. Dashboards that exist only in Superset's database die with the volume — and this repo has
  already lost untracked work twice.
