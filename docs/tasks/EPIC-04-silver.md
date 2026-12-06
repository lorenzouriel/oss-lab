# EPIC-04 — Silver / conformed (Phase 4)

**Points:** 60 · **Depends on:** EPIC-02 · **Blocks:** EPIC-05

## Goal

The hard epic, and the one with the real engineering in it. Dimensions live in Postgres while facts
live in SQL Server, MongoDB and files — **silver is where the cross-store FK graph actually gets
stitched**. It is also the only place integrity is enforced, because **no source database has a single
PK, FK or index** (fact 3): `pandas.to_sql` emits none.

---

### OSS-050 — Load-semantics framework
**Points:** 5 · **Depends on:** EPIC-02

Per-table `snapshot` (latest `_batch_id` wins) or `append` (dedup on business key), declared in dbt
`meta` rather than hardcoded per model.

**Acceptance criteria**
- [ ] A macro resolves semantics from `meta`, defaulting to `snapshot`.
- [ ] Switching one table to `append` requires no model edit.
- [ ] Documented why `snapshot` is the v1 default.

**Watch out**
- `snapshot` mirrors `generate`'s whole-table replace exactly (fact 1) and is correct for the v1 batch
  flow. `stream`-mode operation is what flips tables to `append` — it's an *Open item*, so build the
  seam, not the feature.

---

### OSS-051 — Conformed dimensions (SCD1)
**Points:** 5 · **Depends on:** OSS-050

Six dims: customers, products, employees, suppliers, stores, warehouses.

**Acceptance criteria**
- [ ] `unique` + `not_null` on every dim key.
- [ ] `products` keyed on `sku`.
- [ ] Contracts enforced (see OSS-060).

**Watch out**
- **SCD1 is the honest choice, and SCD2 would be theatre.** `master_data` is not in `FACT_DOMAINS`, so
  dims are written by `generate` only and *never change* (fact 11). Don't build history that cannot exist.
- Columns that exist but are always null — don't add `not_null`: `stores.manager_employee_id`,
  `warehouses.manager_id`, `campaigns.owner_employee_id`, `purchase_orders.notes`.

---

### OSS-052 — Timestamp normalisation + Mongo casting
**Points:** 3 · **Depends on:** OSS-050

**Acceptance criteria**
- [ ] Mongo ISO-8601 strings cast to `timestamp`.
- [ ] All naive timestamps treated as UTC, stated once in a macro.
- [ ] XLSX/CSV varchar columns cast to real types here.

**Watch out**
- Timestamps are naive and containers run `TZ=UTC`, so naive **is** UTC (fact 9). Assert it rather than
  silently assuming it.

---

### OSS-053 — FX normalisation to BRL
**Points:** 5 · **Depends on:** OSS-052

**Acceptance criteria**
- [ ] Joins `fx_rates` on exact `(date, from_currency, to_currency)`.
- [ ] **Never inverts a rate** to derive the opposite direction.
- [ ] No gap-filling logic.
- [ ] A test asserts no inversion occurs.

**Watch out**
- `fx_rates` is **not triangular-arbitrage consistent** and `BRL→USD ≠ 1/(USD→BRL)` — each pair is an
  independent random walk (fact 10). Inverting produces plausible, wrong numbers.
- It covers **every day including weekends**, so there are no gaps. Don't write gap-filling that will
  never fire.
- BRL because HQ is São Paulo.

---

### OSS-054 — Conformed facts + cross-store stitching
**Points:** 13 · **Depends on:** OSS-051, OSS-053

**Split before starting** — likely one story per domain (sales, finance, supply chain, marketing,
support, HR, manufacturing, social).

**Acceptance criteria**
- [ ] Every fact resolves its dimension keys regardless of source store.
- [ ] `shopping_cart_events.product_id` renamed to `product_sku`.
- [ ] No trap column from fact 14 is modelled.

**Watch out**
- `shopping_cart_events.product_id` holds a **SKU**, not a product id (fact 12).
- Mongo joins use `id`, never `_id`.

---

### OSS-055 — Cross-store FK test suite
**Points:** 8 · **Depends on:** OSS-054

The core value of the whole epic.

**Acceptance criteria**
- [ ] `relationships` tests for all **10** FKs asserted by rcd-corp's own integrity test.
- [ ] `relationships` tests for the ~**19** further real-but-untested cross-store FKs.
- [ ] A consolidated `assert_no_orphan_cross_store_fks.sql` singular test.

**Watch out**
- `web_sessions.customer_id` is **30% null** by design — use a `where` clause, don't add `not_null`.
- `attendance` → `employees` holds as a subset only (500 sampled employees).

---

### OSS-056 — Business-key uniqueness tests
**Points:** 5 · **Depends on:** OSS-054

**The tests that earn their keep.** These catch the `stream` re-emission bug, which is the single most
likely real failure mode in the pipeline.

**Acceptance criteria**
- [ ] `dbt_utils.unique_combination_of_columns` on: `attendance (employee_id, date)`,
      `fx_rates (date, from_currency, to_currency)`, `social_ad_spend (date, platform)`,
      `budgets (department, year, quarter, category)`, `social_accounts (handle, platform)`,
      `web_sessions (session_id)`.

**Watch out**
- `stream` re-emits a rolling 60-day window with **brand-new UUIDs** each tick (fact 2), so a `unique`
  test on `id` would never notice the duplication. Keying on business columns is the entire point.
- `social_accounts` re-appends all 36 docs every tick; `attendance` re-emits the same
  `(employee_id, date)` grain with a fresh `id`.

---

### OSS-057 — Severity triage for benign anomalies
**Points:** 5 · **Depends on:** OSS-055

**The most important testing decision in the project.** Get it wrong and the suite is red on day one and
everyone learns to ignore it.

**Acceptance criteria**
- [ ] `returns.created_at` predating its order → singular test at `severity: warn`.
- [ ] 40% of `social_posts.posted_at` disagreeing with `date` → `warn` with a `warn_if` threshold.
- [ ] `attendance` 500-employee coverage → warn-level row-count test.
- [ ] `web_sessions.customer_id` 30% null → no `not_null`, documented.
- [ ] Always-null columns → deliberately no `not_null`, each with a comment.
- [ ] Every decision carries a one-line "why this is expected" note in YAML.

**Watch out**
- All of these are **generator behaviour, not data bugs** (fact 13). A reviewer must be able to tell
  "known-benign" from "nobody has looked at this yet" without reading rcd-corp's source.

---

### OSS-058 — dbt unit tests
**Points:** 5 · **Depends on:** OSS-050…054

Fixture-driven, no source data. Tier 2.

**Acceptance criteria**
- [ ] `test_dedup_keeps_latest_batch` — two `_batch_id`s, same key → latest row only.
- [ ] `test_stream_duplicate_collapse` — same `(employee_id, date)`, two UUIDs → 1 row.
- [ ] `test_fx_never_inverts` — only `BRL→USD` given; `USD→BRL` must not silently invert.
- [ ] `test_mongo_iso_string_cast` — ISO string → timestamp, naive as UTC.
- [ ] `test_hashtags_split` — comma-joined string → array.
- [ ] `test_product_id_is_sku` — maps to `product_sku`.
- [ ] `test_xlsx_varchar_cast` — `float64`-drifted int and `datetime64`-drifted date cast correctly.

---

### OSS-059 — Exclude pseudo-FK trap columns
**Points:** 2 · **Depends on:** OSS-054

**Acceptance criteria**
- [ ] None of the 7 trap columns is joined on or tested with `relationships`.
- [ ] Each is documented as intentionally unjoinable.

**Watch out**
- They look exactly like FKs: `ab_test_exposures.session_id` does **not** join `web_sessions`;
  `web_sessions.utm_campaign` is `camp_01`–`camp_49`, not a `campaigns.id`; `email_events.email` is
  assigned by row index and unrelated to `customer_id` (fact 14).

---

### OSS-060 — Contracts on silver dimensions
**Points:** 3 · **Depends on:** OSS-051

**Acceptance criteria**
- [ ] `enforced: true` contracts on all six dims with explicit types.
- [ ] A deliberate type change fails `dbt build` loudly.

**Watch out**
- The point is that source drift breaks the build instead of quietly changing a dashboard.
