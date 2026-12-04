---
id: S06
feature: OSS_LAKEHOUSE_LAB
title: "Make the sources mutate so CDC emits u and d events"
status: backlog
depends_on: [S02]
agent: python-developer
files: [libs/osslab/src/osslab/mutate/lifecycles.py, libs/osslab/src/osslab/mutate/runner.py, services/mutator/Dockerfile, services/mutator/entrypoint.sh, services/mutator/README.md, tests/unit/test_lifecycles.py]
updated: 2026-12-04
---

## Story 6: Make the sources mutate so CDC emits u and d events (`services/mutator/`, `osslab/mutate/`)

**Description:** rcd-corp's sinks are insert-only and its state machines resolve to terminal
states at generation time, so without this service Debezium only ever emits `c` and SCD2,
tombstones and MERGE are all untestable. The mutator advances non-terminal rows **one step per
tick** and occasionally deletes one as a GDPR-erasure demo. Depends only on Story 2 — it needs
Postgres and `osslab`, not Kafka — so it can land in parallel with Stories 3–5. It is a
precondition for AT-003 and AT-004, which Story 7 asserts. Manifest rows 61–65, 103.

**Actual Plan**

1. Create `libs/osslab/src/osslab/mutate/lifecycles.py` (row 61). Import the state machines
   from rcd-corp rather than reimplementing them, and map each to the Postgres table and column
   it drives — verified against `../rcd-corp/rcd_data/utils/state_machines.py` and
   `../rcd-corp/docs/sources/postgres.md`:

   | Machine | class line | Table | Column | Terminal states |
   |---|---|---|---|---|
   | `OrderLifecycle` | `state_machines.py:41` | `public.orders` | `status` (`postgres.md:218`) | cancelled, delivered, refunded, lost |
   | `TicketLifecycle` | `:63` | `public.tickets` | `status` (`:360`) | closed |
   | `LeadPipeline` | `:85` | `public.leads` | `status` (`:329`) | won, lost |
   | `ShipmentTracking` | `:101` | `public.shipments` | `status` (`:383`) | delivered, returned_to_sender, cancelled |

   **DESIGN ADR-014 / manifest row 61** record this: only **4** of the 6 machines apply to
   Postgres in M1. `RecruitmentFunnel` (`:118`) drives `recruitment_pipeline`,
   which routes to **CSV** (`routing.py:100`), and `ProductionRunStatus` (`:134`) drives
   `production_runs`, which routes to **SQL Server** (`routing.py:76`) and so belongs to M2.
   Expose the mapping as a module-level `LIFECYCLES: dict[str, LifecycleSpec]` keyed by table.
2. Add `advance_once(machine: StateMachine, state: str, rng: np.random.Generator) -> str` to
   `lifecycles.py` as a thin wrapper over `machine.run(start_state=state, rng=rng,
   max_steps=1)` — DESIGN **ADR-014**. **This is the single most important detail in the
   story.** `StateMachine.run`
   defaults to `max_steps=20` (`state_machines.py:16-34`) and loops until a terminal state —
   calling it with the default would jump `pending → delivered` in one UPDATE, producing one
   `u` event and one SCD2 version. `max_steps=1` draws exactly one transition, so a row walks
   `pending → paid → picked → shipped` across successive ticks and AT-003's "≥2 versions"
   becomes reachable. Verified: with `max_steps=1` the loop body runs once, returns early if
   already terminal, otherwise assigns one drawn state and falls out of the loop.
3. Create `libs/osslab/src/osslab/mutate/runner.py` (row 62). `tick(engine, rng) -> TickResult`
   does, per table in `LIFECYCLES`:
   (a) `SELECT id, status FROM public.<table> WHERE status NOT IN (<terminal>) ORDER BY random()
   LIMIT :batch` — `MUTATE_BATCH_SIZE` default 25;
   (b) for each row compute `advance_once(...)` and skip it if the state is unchanged (no
   no-op UPDATE, because a no-op still produces a `u` event and would pollute SCD2 with a
   version where nothing changed);
   (c) `UPDATE public.<table> SET status = :new WHERE id = :id` in **one transaction per
   table**, so a tick is atomic per table;
   (d) with probability `MUTATE_DELETE_RATE` (default `0.01`) issue one
   `DELETE FROM public.customers WHERE id = :id` against a customer with no non-terminal
   orders — framed as GDPR erasure; log it at `info` with `event="erasure"`.
   Use SQLAlchemy Core with bound parameters only; never f-string a table name that is not a
   `LIFECYCLES` key. `products` is keyed on `sku` not `id`, but no lifecycle touches it, so the
   runner's `id` assumption is safe — assert the key column via the spec rather than hardcoding.
4. Emit three metrics from `osslab.observability`: `mutations_total{table,op}`,
   `mutations_skipped_total{table,reason}` and `mutate_tick_seconds`. S08's alert rules use
   `mutations_total` to prove the mutator is alive.
5. Create `services/mutator/Dockerfile` (row 63) from `python:3.11-slim-bookworm`. Install
   `libs/osslab[mutate]` (sqlalchemy + psycopg2-binary + numpy — **not** the full rcd-corp
   dependency set; the mutator needs no pandas, pyodbc or faker). Pull in only the three files
   the state machines need via the same named build context Story 2 established
   (`additional_contexts: {rcd: ${RCD_REPO_PATH}}`):
   `COPY --from=rcd rcd_data/__init__.py rcd_data/utils/__init__.py
   rcd_data/utils/state_machines.py`. Verified safe: both `__init__.py` files contain only a
   docstring, and `state_machines.py` imports nothing but `dataclasses` and `numpy`, so no
   transitive pull-in occurs. Set `ENV PYTHONPATH=/app`. Do **not** `pip install -e` against
   rcd-corp — that would write `rcd_data.egg-info` into a repository the DEFINE requires to
   stay unmodified.
6. Create `services/mutator/entrypoint.sh` (row 64): `set -euo pipefail`; wait for
   `pg_isready`; then wait for a non-terminal row to exist at all (Story 2's generate must have
   finished and the replica identity applied — poll with a bounded timeout and **fail loudly**
   rather than spinning silently); then loop `python -m osslab.mutate.runner` every
   `${MUTATE_INTERVAL:-30}` seconds. Trap `SIGTERM` for a clean exit. Add the service to the
   `sources` profile with `depends_on: {generator: {condition: service_started}}`.
7. Create `services/mutator/README.md` (row 65): the insert-only finding and why this service
   exists; that rcd-corp's sinks use `if_exists="append"` on stream
   (`docs/sources/postgres.md:29`) and its state machines resolve to terminal states at
   generation time, so nothing ever changes in place; the `max_steps=1` rule from step 2 and
   what breaks without it; the four-not-six machine correction; and that `DELETE` is a
   deliberate, rate-limited erasure demo, not a bug.
8. Create `tests/unit/test_lifecycles.py` (row 103): for each of the four machines, 1000
   `advance_once` draws from every non-terminal state land only in states that machine's
   `transitions` permits (no out-of-machine transitions); a terminal state is returned
   unchanged; `advance_once` from `pending` **never** returns `delivered` in one call (the
   `max_steps` regression guard); `LIFECYCLES` contains exactly four entries and no SQL Server
   or CSV table. Seed `np.random.default_rng(42)` for determinism. No database required.

**Architecture**

```text
mutator (every MUTATE_INTERVAL=30s)
   │
   ├─ per table in LIFECYCLES  (orders, tickets, leads, shipments — 4, not 6)
   │     SELECT id, status WHERE status NOT IN (terminal) LIMIT 25
   │         ▼
   │     advance_once(machine, state, rng) == machine.run(..., max_steps=1)
   │         │                                            ▲
   │         │                         default max_steps=20 would jump to terminal
   │         │                         → one u event, one SCD2 version → AT-003 fails
   │         ├─ unchanged → skip (a no-op UPDATE still emits u)
   │         ▼
   │     UPDATE public.<t> SET status=:new WHERE id=:id   (1 txn per table)
   │
   └─ p=MUTATE_DELETE_RATE (0.01) → DELETE FROM public.customers  [GDPR erasure]
            │
            ▼  WAL ──▶ Debezium u / d ──▶ bronze (S05) ──▶ scd_orders (S07)  AT-003 / AT-004
```

**Acceptance Criteria**

- [ ] Within 10 minutes of the mutator starting, `rcd.public.orders` carries **≥1 `u`** event
      and the stack has produced **≥1 `d`** event on some table
- [ ] `advance_once` from `pending` never returns a terminal state in a single call; a row
      observed over four ticks shows at least three distinct `status` values
- [ ] `LIFECYCLES` has exactly 4 entries — `orders`, `tickets`, `leads`, `shipments` — and
      contains no `production_runs` or `recruitment_pipeline`
- [ ] A tick where a draw returns the current state issues **0** `UPDATE` statements and
      increments `mutations_skipped_total`
- [ ] `UPDATE` succeeds against Postgres — proving Story 2's `REPLICA IDENTITY FULL` ran; if it
      has not, the entrypoint fails loudly with a named cause rather than looping
- [ ] Every `UPDATE`/`DELETE` uses bound parameters; no table name is interpolated from
      anything but a `LIFECYCLES` key
- [ ] The mutator image contains no pandas, pyodbc or faker, and
      `git -C ../rcd-corp status --porcelain` is empty after the image builds
- [ ] `SIGTERM` stops the container within 5 s with exit code 0
- [ ] `pytest tests/unit/test_lifecycles.py` passes with no database and no container
- [ ] `MUTATE_DELETE_RATE=0` produces zero deletes over 20 ticks
