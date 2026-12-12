# Runbooks

| Runbook | Covers | Phase |
|---|---|---|
| `deploy.md` | VM prep, networks, stack start order | 1 |
| `backup-restore.md` | Proxmox snapshots and per-service backups (PLAN.md 14) | 6 |
| `cdc-recovery.md` | connector failure, replay, offset and checkpoint reset | 3 |
| `iceberg-maintenance.md` | compaction, snapshot expiry, orphan files | 4 |
| `incident-response.md` | triage order, dashboards, escalation | 6 |

Each is written when its phase lands; a procedure that has not been executed
once is not a runbook.
