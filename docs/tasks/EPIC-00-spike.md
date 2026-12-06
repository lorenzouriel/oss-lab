# EPIC-00 — Prove the write paths (Phase 0)

**Points:** 21 · **Status:** partially executed 2026-12-05 · **Blocks:** everything

## Goal

Prove that DuckDB and Trino can both read and write **one** Iceberg catalog on SeaweedFS before any
pipeline is built on top of that assumption. DuckDB can only write Iceberg through an attached REST
catalog, and that path had never been exercised against SeaweedFS.

## Why it blocks

If the DuckDB write path is unusable, the bronze file-ingestion design changes shape. That is a cheap
discovery now and an expensive one after 49 bronze models exist.

## Already proven (spike run 2026-12-05 — 5/10 checks)

Trino → Iceberg works completely, and `sts-enabled: false` is accepted by Lakekeeper. The five
failures were all configuration. See [PLAN.md § Findings from a partial spike run](../PLAN.md).
Stories below are marked `[done]` / `[redo]` accordingly — the code was lost to a `git clean`, so
everything needs re-creating, but the *answers* are known.

---

### OSS-001 — SeaweedFS with working S3 gateway `[redo]`
**Points:** 2 · **Depends on:** —

Single-process SeaweedFS (`master+volume+filer+s3`) with static identities, since 4 containers buys
nothing in a lab.

**Acceptance criteria**
- [ ] `weed server` runs with `-s3 -s3.config=/etc/seaweedfs/s3.json`.
- [ ] `infra/seaweedfs/s3.json` grants one identity `Admin,Read,Write,List,Tagging`.
- [ ] Container reports `healthy`.
- [ ] S3 port answers from the host.

**Watch out**
- **`-ip=seaweedfs` requires `-ip.bind=0.0.0.0`.** `-ip` sets the advertised *and* bound address, so
  without the bind flag every in-container `localhost` probe is refused forever.
- Probe the **master** (`:9333/cluster/status`), not S3. S3 correctly returns `403` until a request is
  signed, and `wget --spider` treats `403` as failure.

---

### OSS-002 — Lakekeeper + metadata Postgres `[redo]`
**Points:** 2 · **Depends on:** OSS-001

**Acceptance criteria**
- [ ] A `migrate` one-shot container runs to completion before `serve` starts.
- [ ] `LAKEKEEPER__PG_DATABASE_URL_READ` / `_WRITE` / `__PG_ENCRYPTION_KEY` / `__BASE_URI` set.
- [ ] `GET /management/v1/info` returns 200.

**Watch out**
- `migrate` and `serve` are separate invocations of the same image; `serve` against an unmigrated
  database fails confusingly.

---

### OSS-003 — Bootstrap bucket + warehouse `[done, redo code]`
**Points:** 3 · **Depends on:** OSS-002

Idempotent script: create the S3 bucket, bootstrap the Lakekeeper server, create the warehouse.

**Acceptance criteria**
- [ ] Re-running the script is a no-op that exits 0.
- [ ] Storage profile uses `flavor: s3-compat`, `path-style-access: true`, **`sts-enabled: false`**.
- [ ] Warehouse `endpoint` is the **in-network** address (`http://seaweedfs:8333`), not `localhost`.

**Watch out**
- **SeaweedFS has no STS/AssumeRole.** Leaving `sts-enabled: true` fails warehouse creation when
  Lakekeeper probes for it. Credential vending is therefore impossible — every engine carries static keys.
- The server needs a one-time `POST /management/v1/bootstrap`; treat `400`/`409` as already-done.

---

### OSS-004 — Trino Iceberg catalog + write proof `[done, redo code]`
**Points:** 3 · **Depends on:** OSS-003

**Acceptance criteria**
- [ ] `iceberg.properties` uses `iceberg.catalog.type=rest` against `http://lakekeeper:8181/catalog`.
- [ ] `fs.native-s3.enabled=true` with static keys + `s3.path-style-access=true`.
- [ ] `CREATE SCHEMA`, `CREATE TABLE`, `INSERT`, `MERGE INTO`, `EXECUTE optimize` all succeed.

**Watch out**
- **`MERGE INTO` is the one that matters** — silver/gold incremental models depend on it. Proven working.

---

### OSS-005 — DuckDB → Iceberg write, from inside the network `[redo]`
**Points:** 5 · **Depends on:** OSS-003

**Acceptance criteria**
- [ ] `ATTACH` succeeds with `AUTHORIZATION_TYPE 'none'`.
- [ ] An S3 secret is created with `URL_STYLE 'path'`, `USE_SSL false`.
- [ ] `CREATE TABLE` + `INSERT INTO` succeed against `bronze`.
- [ ] Runs **in a container on `rcd-corp_default`**, not from the host.

**Watch out**
- **DuckDB's `iceberg` extension defaults to `oauth2`** and fails instantly against an unsecured
  Lakekeeper: `AUTHORIZATION_TYPE is 'oauth2', yet no 'secret' was provided`. This blocked *every*
  DuckDB check in the first run — none of them were write-capability failures.
- **Lakekeeper advertises its `LAKEKEEPER__BASE_URI` in `/v1/config`**, so a host-run client follows
  `http://lakekeeper:8181` and dies on name resolution. Not just a nuisance: it confirms file-ingestion
  belongs in a container, which is how it will run as an Airflow task anyway.
- Only `CREATE TABLE` + `INSERT INTO` are needed. Do not rely on `CREATE OR REPLACE TABLE`.

---

### OSS-006 — PyIceberg fallback append `[redo]`
**Points:** 3 · **Depends on:** OSS-003

Prove the documented fallback in the same run, so it isn't discovered under pressure later.

**Acceptance criteria**
- [ ] `RestCatalog` configured with `s3.path-style-access=true` + static keys.
- [ ] DuckDB reads → Arrow → `table.append(arrow_table)` commits.
- [ ] Also runs in-network.

---

### OSS-007 — Cross-engine visibility gate `[redo]`
**Points:** 2 · **Depends on:** OSS-004, OSS-005

**The actual gate.** Either direction failing means the two engines are not sharing one catalog.

**Acceptance criteria**
- [ ] Trino reads a table DuckDB created, with correct row count.
- [ ] DuckDB reads a table Trino created, with correct row count.
- [ ] The spike script prints a single clear verdict and exits non-zero on failure.

---

### OSS-008 — Record the ingestion-commit decision (ADR)
**Points:** 1 · **Depends on:** OSS-007

**Acceptance criteria**
- [ ] `docs/adr/0001-file-ingestion-commit-mechanism.md` records DuckDB-direct vs PyIceberg, with the
      evidence from the spike.
- [ ] If DuckDB-direct won, note that only append operations are sanctioned.
- [ ] PLAN.md's Phase 0 findings section is reconciled with the final outcome.
