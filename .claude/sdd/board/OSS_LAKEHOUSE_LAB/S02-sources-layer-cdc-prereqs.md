---
id: S02
feature: OSS_LAKEHOUSE_LAB
title: "Boot the sources layer with CDC prerequisites met"
status: backlog
depends_on: [S01]
agent: data-platform-engineer
files: [compose.yaml, Makefile, platform/0-sources/postgres/init/01_publication.sql, platform/0-sources/postgres/init/02_replica_identity.sql, platform/0-sources/generator/Dockerfile, platform/0-sources/generator/entrypoint.sh, platform/0-sources/README.md]
updated: 2026-12-04
---

## Story 2: Boot the sources layer with CDC prerequisites met (`compose.yaml`, `platform/0-sources/`)

**Description:** Creates the profile-gated `compose.yaml` and `Makefile` harness, then the
`sources` profile itself: Postgres 16 with `wal_level=logical`, and a generator container that
populates it once and streams forever. Prerequisite for every other story — S03 and S05 both
extend this `compose.yaml`, and S05's Debezium connector cannot replicate `UPDATE`/`DELETE` at
all until this story's replica-identity step runs. Manifest rows 2, 3, 10–14.

**Actual Plan**

1. Create `compose.yaml` (row 3) with `name: oss-lab` and six profiles declared:
   `sources`, `lakehouse`, `batch`, `streaming`, `serving`, `observability`. **Every**
   published port binds `127.0.0.1` explicitly (`"127.0.0.1:5432:5432"`), never the bare
   `"5432:5432"` short form — the DESIGN Security section makes this non-negotiable. Add a
   top-level `x-osslab-logging` anchor (`driver: json-file`, `max-size: 10m`, `max-file: "3"`)
   and reuse it on every service, so a runaway Flink job cannot fill the disk.
2. Add the `postgres` service to the `sources` profile: `image: postgres:16-alpine`,
   `command: ["postgres", "-c", "wal_level=logical", "-c", "max_replication_slots=4",
   "-c", "max_wal_senders=4"]`. `wal_level` is a **server parameter and cannot be set from
   SQL**, so it belongs here and nowhere else. Healthcheck
   `pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}`, interval 5s, retries 10. Named volume
   `pgdata:/var/lib/postgresql/data`.
3. Create `platform/0-sources/postgres/init/01_publication.sql` (row 11):
   `CREATE PUBLICATION rcd_pub FOR ALL TABLES;` plus
   `CREATE ROLE rcd_repl WITH LOGIN REPLICATION PASSWORD '${POSTGRES_PASSWORD}';` and
   `GRANT SELECT ON ALL TABLES IN SCHEMA public TO rcd_repl;`.
   **Why `FOR ALL TABLES` (now DESIGN ADR-013, manifest row 11):**
   `rcd-corp/docs/sources/postgres.md:28-29` states `generate` uses
   `if_exists="replace"` — "each table is **dropped and recreated**". A publication naming
   tables explicitly would (a) fail at `initdb` time because no table exists yet, and
   (b) be invalidated by every `generate`. `FOR ALL TABLES` is valid against an empty database
   and survives DROP/CREATE. The 16-table list still exists as the `table.include.list` in
   S05's `connector.json`, which is where AT-010 guards it.
4. Create `platform/0-sources/postgres/init/02_replica_identity.sql` (row 12): one
   `ALTER TABLE public.<t> REPLICA IDENTITY FULL;` per the 16 Postgres tables, read verbatim
   from `../rcd-corp/rcd_data/routing.py:53-71` (`customers, products, employees, suppliers,
   stores, warehouses, orders, order_items, payments, invoices, campaigns, leads, tickets,
   shipments, purchase_orders, returns`). Wrap each in
   `DO $$ BEGIN ... EXCEPTION WHEN undefined_table THEN NULL; END $$;` so a partial generate
   does not abort the script.
   **This file is NOT mounted into `/docker-entrypoint-initdb.d`** (DESIGN ADR-013, manifest
   row 12) — the tables do not exist at first boot. It is applied by step 6 after `generate`. `postgres.md:32` states verbatim:
   *"No indexes, primary keys or foreign keys are created — `to_sql` doesn't emit them."*
   With no primary key and the default `REPLICA IDENTITY DEFAULT`, Postgres **rejects**
   `UPDATE`/`DELETE` on a published table, so S06's mutator and ADR-003's before-images both
   depend on this step. Mount only `01_publication.sql` into `/docker-entrypoint-initdb.d/`.
5. Create `platform/0-sources/generator/Dockerfile` (row 13). Base
   `python:3.11-slim-bookworm`. Install the msodbcsql18 driver exactly as
   `../rcd-corp/Dockerfile:5-11` does (validates A-010, and M2 needs it), plus `postgresql-client`
   for step 6's `psql`. Pull rcd-corp in through a **named additional build context** rather
   than a parent-directory context, so the build never sees the sibling labs and
   `../rcd-corp` stays unmodified:
   `COPY --from=rcd requirements.txt pyproject.toml ./`, `RUN pip install --no-cache-dir -r
   requirements.txt`, `COPY --from=rcd rcd_data/ ./rcd_data/`. Do **not** run
   `pip install -e` against the mounted repo — that writes `rcd_data.egg-info` into rcd-corp.
   Instead set `ENV PYTHONPATH=/app` and invoke `python -m rcd_data.main`, which works because
   `../rcd-corp/rcd_data/main.py:463-464` has an `if __name__ == "__main__": app()` guard.
   In `compose.yaml`: `build: {context: ./platform/0-sources/generator, additional_contexts:
   {rcd: "${RCD_REPO_PATH:-../rcd-corp}"}}`. Paths under `additional_contexts` resolve against
   the project directory — verify this resolution on first build, and confirm BuildKit is
   active (required for `additional_contexts`).
6. Create `platform/0-sources/generator/entrypoint.sh` (row 14), `set -euo pipefail`, strictly
   ordered — this ordering is the story's core deliverable:
   (a) block until `pg_isready`;
   (b) if `/state/.generated` is absent, run
   `python -m rcd_data.main generate --profile "${RCD_PROFILE}" --sink native --seed 42`,
   then `touch /state/.generated`. **Never** re-run `generate` while the sentinel exists —
   it is `DROP`+recreate and invalidates the replication slot (AT-016);
   (c) `psql -v ON_ERROR_STOP=1 -f /init/02_replica_identity.sql` — after (b), because the
   tables must exist;
   (d) `exec python -m rcd_data.main stream --profile "${RCD_PROFILE}" --sink native
   --interval "${RCD_STREAM_INTERVAL:-300}" --rows-per-tick "${RCD_ROWS_PER_TICK:-25}"`.
   Flag names verified against `../rcd-corp/rcd_data/main.py:386-392`; `--interval 0` means
   fire-once, so never pass `0`. `stream` loads its FK cache from existing output
   (`main.py:398`), so (b) is a hard precondition. Mount `${RCD_OUTPUT_DIR}` read-write (the
   file sinks write there) and a named `genstate:/state` volume for the sentinel.
7. Create `Makefile` (row 2) with `.PHONY` targets `sources`, `lakehouse`, `batch`,
   `streaming`, `serving`, `observability` — each `docker compose --profile $@ up -d --wait`
   — plus `up` (all profiles), `down`, `logs`, `ps`, `reset-parquet`
   (`rm -rf $(RCD_OUTPUT_DIR)/parquet/*/stream_*.parquet`, the true reset documented at
   `../rcd-corp/docs/sources/parquet.md:62`), and `nuke` (`down -v`, prompting first).
   `--wait` is what makes "boots to healthy in < 5 min" assertable rather than aspirational.
   Later stories add only their own services, never a new target pattern.
8. Create `platform/0-sources/README.md` (row 10): why oss-lab owns the source containers
   (rcd-corp cannot be modified, so `wal_level` must be set here), the `01`/`02` split and why
   `02` is not an initdb script, the generate-once rule, and the two PK exceptions found in
   `docs/sources/postgres.md` — `products` is keyed on **`sku`** (`postgres.md:108`), not `id`.
   The DEFINE calls `web_sessions.session_id` "the only table in the project breaking that
   convention"; that is wrong, and S05/S07 must key `products` on `sku`.

**Architecture**

```text
make sources
   │
   ├─▶ postgres:16-alpine  [-c wal_level=logical]
   │        └─ initdb: 01_publication.sql → PUBLICATION rcd_pub FOR ALL TABLES
   │                                        + role rcd_repl (REPLICATION, SELECT)
   └─▶ generator  (build context=generator/, additional_contexts: rcd=../rcd-corp)
            entrypoint.sh
              (a) wait pg_isready
              (b) [no sentinel] rcd-data generate --sink native  → 16 PG tables
                                                                 → output/parquet/*/data.parquet
              (c) psql 02_replica_identity.sql  ← REQUIRED: no PKs exist, so
                                                   UPDATE/DELETE would be rejected  [S06]
              (d) exec rcd-data stream --interval 300   (forever, INSERT-only)
```

**Acceptance Criteria**

- [ ] `make sources` brings both services to `healthy` in under 5 minutes on a cold volume
- [ ] `SHOW wal_level;` returns `logical`; `SELECT pubname FROM pg_publication;` returns `rcd_pub`
- [ ] All 16 Postgres tables from `routing.py:53-71` exist after first boot and
      `SELECT relreplident FROM pg_class WHERE relname='orders'` returns `f` (FULL)
- [ ] `UPDATE public.orders SET status='paid' WHERE id=(SELECT id FROM public.orders LIMIT 1)`
      succeeds — proving the replica-identity step ran and S06 is unblocked
- [ ] Restarting the generator container does **not** re-run `generate`: row counts are
      unchanged and `/state/.generated` still exists
- [ ] `docker compose config` shows every published port bound to `127.0.0.1`, zero on `0.0.0.0`
- [ ] The generator image build never reads any sibling directory other than
      `${RCD_REPO_PATH}`, and `git -C ../rcd-corp status --porcelain` is empty after the build
- [ ] `python -m rcd_data.main --help` works inside the image without `pip install -e`
- [ ] `make reset-parquet` removes only `stream_*.parquet` and leaves every `data.parquet`
- [ ] `02_replica_identity.sql` is absent from the Postgres service's
      `/docker-entrypoint-initdb.d` mount
