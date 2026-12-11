# EPIC-00 — Prove the write paths (Phase 0)

**Points:** 21 · **Status:** partially executed 2026-12-05 · **Blocks:** everything

## Goal

Prove that a file read outside Trino can be committed to the **one** Iceberg catalog on SeaweedFS and
read back by Trino, before any pipeline is built on that assumption.

## Why it blocks

If the file write path is unusable, the bronze file-ingestion design changes shape. That is a cheap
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
- [x] `infra/config/seaweedfs-s3.json` grants one identity `Admin,Read,Write,List,Tagging`.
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

### OSS-005 — pandas reads rcd-corp's real files `[done]`
**Points:** 2 · **Depends on:** OSS-003

Replaces the original DuckDB story. One query engine only — files are read by a library.

**Acceptance criteria**
- [x] A real file from `/sources` (not a fixture) is read as **all-string**.
- [x] The four provenance columns are stamped in one loop, not four copies.
- [x] Runs **in a container on `rcd-corp_default`**, not from the host.

**Watch out**
- `dtype=str` alone is not enough: without `keep_default_na=False` pandas turns empty strings into
  `NaN` and the all-string guarantee breaks silently.
- Mount is `/sources`, read-only. Never `/output`.

---

### OSS-006 — PyIceberg commits the Arrow table `[done]`
**Points:** 3 · **Depends on:** OSS-003

**Acceptance criteria**
- [x] `RestCatalog` with `s3.path-style-access=true` + static keys, `py-io-impl` = `PyArrowFileIO`.
- [x] pandas → Arrow → `table.append(arrow_table)` commits.
- [x] Runs in-network.

**Watch out**
- The warehouse needs **`remote-signing-enabled: false`**. Left `true`, Lakekeeper forces
  `FsspecFileIO` on the client, which needs `s3fs` and breaks the writer.
- **Do not verify with `tbl.scan().to_arrow()`.** PyIceberg 0.12's Avro decoder raises
  `Negative size passed to PyBytes_FromStringAndSize` on Lakekeeper's gzip manifest list. Assert the
  snapshot summary's `added-records` instead; Trino does the real read-back in OSS-007.

---

### OSS-007 — Cross-writer visibility gate `[done]`
**Points:** 2 · **Depends on:** OSS-004, OSS-006

**The actual gate.** Trino is the only reader that matters — it is what reads bronze.

**Acceptance criteria**
- [x] Trino reads the table PyIceberg committed, with the correct row count.
- [x] The four provenance columns survive the round trip, and `_batch_id` is single-valued.
- [x] The business grain is intact (`fx_rates` on `(date, from_currency, to_currency)`).
- [x] The spike prints one verdict and exits non-zero on failure.

**Watch out**
- **SeaweedFS must be ≥ 4.x.** On 3.80 an `aws-chunked` upload is stored with its HTTP chunk framing
  intact: the manifest Avro begins `706\r` instead of `Obj\x01` and nothing can read it. The symptom
  is `Error processing metadata for table` from Trino **while `$snapshots` still reads fine** — that
  metadata comes inline from Lakekeeper, so only the S3-resident Avro is corrupt.
- If this fails, check the object's first four bytes before suspecting Iceberg.

---

### OSS-008 — Record the ingestion-commit decision (ADR)
**Points:** 1 · **Depends on:** OSS-007

**Acceptance criteria**
- [ ] `docs/adr/0001-file-ingestion-commit-mechanism.md` records the reader and the commit mechanism,
      with the evidence from the spike.
- [ ] Note that only `append` is sanctioned.
- [ ] PLAN.md's Phase 0 findings section is reconciled with the final outcome.
