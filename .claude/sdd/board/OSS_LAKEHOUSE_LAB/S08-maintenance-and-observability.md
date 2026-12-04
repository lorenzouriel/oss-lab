---
id: S08
feature: OSS_LAKEHOUSE_LAB
title: "Compact the lakehouse and alert on the streaming path"
status: backlog
depends_on: [S04, S05]
agent: lakehouse-architect
files: [libs/osslab/src/osslab/lakehouse/maintenance.py, libs/osslab/src/osslab/dags/maintenance.py, pipelines/_platform/maintenance_dag.py, platform/3-streaming/alerts/streaming-rules.yml, platform/5-observability/prometheus/prometheus.yml, platform/4-serving/grafana/provisioning/datasources/prometheus.yaml, platform/4-serving/grafana/provisioning/dashboards/pipeline-health.json, platform/4-serving/grafana/provisioning/dashboards/iceberg-files.json]
updated: 2026-12-04
---

## Story 8: Compact the lakehouse and alert on the streaming path (`osslab/lakehouse/maintenance.py`, `platform/3-streaming/alerts/`)

**Description:** Adds the daily upkeep that keeps Flink's 30-second commits from drowning
Bronze in small files, and the Prometheus/Grafana layer that makes the always-on plane
observable instead of merely running. Satisfies AT-012 and the compaction-visible-in-Grafana
success criterion. Depends on Story 4 (the Airflow image hosts the DAG) and Story 5 (there
must be small files and a connector to alert on). Manifest rows 38, 43, 51, 60, 78, plus two
Grafana dashboards the manifest omits.

**Actual Plan**

1. Create `libs/osslab/src/osslab/lakehouse/maintenance.py` (row 51). Three functions, each
   issuing Trino SQL over the `trino` connection — **not** pyiceberg, because
   `ALTER TABLE ... EXECUTE` is the confirmed Trino surface (A-004/ADR-001, which is why Spark
   stays out of the lab):
   - `optimize(table, file_size_threshold=f"{BRONZE_TARGET_FILE_SIZE_MB}MB")` →
     `ALTER TABLE iceberg.<schema>.<table> EXECUTE optimize(file_size_threshold => '128MB')`
   - `expire_snapshots(table, retention="7d")` →
     `ALTER TABLE ... EXECUTE expire_snapshots(retention_threshold => '7d')`
   - `remove_orphan_files(table, retention="7d")` → same shape.
   **The retention gotcha is a hard failure, not a warning:** `retention_threshold` must be
   **≥** the catalog's `iceberg.expire-snapshots.min-retention` /
   `iceberg.remove-orphan-files.min-retention`, both of which default to `7d`. Story 3 lowered
   both to `1h` in `iceberg.properties`; if that is ever reverted, any threshold under `7d`
   fails. Read the retention from `MAINTENANCE_SNAPSHOT_RETENTION_DAYS` (default 7) and
   `assert` at call time that it is ≥ the configured minimum, so the failure names its cause.
2. Guard `remove_orphan_files` against the concurrent-writer hazard. Flink commits Bronze every
   30 s, so files that are mid-commit can look orphaned; Trino's docs do not address this. Run
   it with a `retention_threshold` of **at least `1d`** — far longer than the longest commit
   window — and never below it, even though the catalog's `min-retention` of `1h` would permit
   it. This is the one maintenance operation that can delete live data.
3. Create `libs/osslab/src/osslab/dags/maintenance.py` (row 60): `build_maintenance_dag()`,
   `schedule="@daily"`, `catchup=False`, enumerating every table in `bronze`, `silver` and
   `gold` from `information_schema` (so a new table never needs a DAG edit) and running, per
   table and in this order: `optimize` → `optimize_manifests` → `expire_snapshots` →
   `remove_orphan_files`. The order matters — `expire_snapshots` after `optimize` so superseded
   snapshots become collectable. Skip `bronze._ingest_state` from `remove_orphan_files` is
   unnecessary, but do exclude it from `optimize` (it is tiny and compaction would churn
   metadata for nothing). Record file count before and after per table and emit
   `iceberg_data_files{schema,table}` through `osslab.observability` — that gauge is what makes
   AT-012 measurable and what the Grafana panel plots. Create
   `pipelines/_platform/maintenance_dag.py` (row 78) as the 3-line factory call.
4. Add `prometheus` to a new `observability` profile and create
   `platform/5-observability/prometheus/prometheus.yml` (**manifest row 118**, added in
   revision 1.3 — the DESIGN named Prometheus in four places but never listed its config file). Scrape jobs: `connect`
   (JMX exporter on the Connect container), `flink` (JobManager/TaskManager metrics reporter),
   `seaweedfs` (`:9324`, enabled by Story 3's `-metricsPort`), `kafka-exporter`, and a
   pushgateway for `osslab`. Mount `streaming-rules.yml` as a `rule_files` entry.
5. **Proposed addition, flag it:** the DESIGN's Observability table says consumer lag comes
   from "Connect and Flink JMX→Prometheus", but neither exposes Kafka **consumer-group** lag
   directly. Add `danielqsj/kafka-exporter` (Apache-2.0, satisfying the OSI constraint) to the
   `observability` profile and alert on its `kafka_consumergroup_lag`. The alternative —
   deriving lag from Flink's `currentOffsets`/`committedOffsets` gauges — is possible but
   fragile and per-partition. Confirm the exporter choice before it hardens.
6. Create `platform/3-streaming/alerts/streaming-rules.yml` (row 38) with the three rules and
   thresholds fixed verbatim by the DESIGN Observability table:
   - `ConnectorNotRunning`: connector state != `RUNNING` **for 1m**
   - `ConsumerLagHigh`: `kafka_consumergroup_lag > 10000` **for 5m**
   - `CheckpointAgeHigh`: Flink last-completed-checkpoint age > **3×** the configured interval
   Add `MutatorStalled` (no increase in `mutations_total` for 10m) — without it a silently dead
   mutator looks identical to a healthy lab that has simply stopped producing `u` events, which
   is the exact failure Story 6 exists to prevent.
7. Create `platform/4-serving/grafana/provisioning/datasources/prometheus.yaml` (row 43) and
   add `grafana` to the `observability` profile with anonymous admin access (local-only lab).
8. Create two dashboard JSONs under
   `platform/4-serving/grafana/provisioning/dashboards/` — **manifest rows 119 and 120**,
   added in revision 1.3 because a success criterion requires one of them:
   `pipeline-health.json` (connector state, consumer lag, checkpoint age, mutation rate,
   `bronze_freshness_seconds{table}`) and `iceberg-files.json` (`iceberg_data_files` per table
   over time, with the compaction drop visible). Provision them with a `dashboards.yaml`
   provider file so there are **zero manual setup steps** after boot.

**Architecture**

```text
maintenance DAG (@daily)                        per table in bronze|silver|gold
   optimize(file_size_threshold=>'128MB')
      ─▶ optimize_manifests
          ─▶ expire_snapshots(retention_threshold=>'7d')   ≥ min-retention (1h in S03)
              ─▶ remove_orphan_files(retention_threshold=>'1d')
                       ▲ NEVER shorter: Flink commits every 30s and mid-commit
                         files look orphaned → this is the one data-loss path
   records iceberg_data_files{schema,table} before/after ──▶ Grafana iceberg-files  AT-012

prometheus  ◄── connect JMX · flink metrics · seaweedfs :9324 · kafka-exporter · pushgateway
   rules: ConnectorNotRunning(1m) · ConsumerLagHigh(>10k,5m) · CheckpointAgeHigh(>3×interval)
          · MutatorStalled(10m)
   └─▶ grafana: pipeline-health, iceberg-files   (provisioned, 0 manual steps)
```

**Acceptance Criteria**

- [ ] After a Bronze table accumulates >200 small files from streaming commits, one
      `maintenance_dag` run drops its file count by **≥50%** with an **identical row count**
      and queryable history (AT-012)
- [ ] The file-count drop is visible as a step change on the `iceberg-files` Grafana panel
- [ ] `expire_snapshots` with a `retention_threshold` below the catalog minimum fails with an
      assertion naming the minimum, rather than a bare Trino error
- [ ] `remove_orphan_files` never runs with a threshold under `1d`, and running the DAG while
      Flink is actively committing loses **0** rows from `bronze.orders`
- [ ] Maintenance runs through `ALTER TABLE ... EXECUTE` over Trino; no Spark image exists in
      `compose.yaml` and pyiceberg performs no maintenance
- [ ] A new table appearing in `bronze` is maintained on the next run with no DAG edit
- [ ] All four alert rules load (`promtool check rules` passes) and fire in a forced-failure
      drill: stopping the Connect container fires `ConnectorNotRunning` within ~1 minute
- [ ] Stopping the mutator fires `MutatorStalled` within ~10 minutes
- [ ] Grafana shows both dashboards and a working Prometheus datasource with **zero** manual
      configuration after `make observability`
- [ ] `bronze_freshness_seconds{table}` is populated and non-stale for every CDC Bronze table
- [ ] Every new published port binds `127.0.0.1`; kafka-exporter is Apache-2.0 (licence audit)
