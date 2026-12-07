# `infra/`

Everything that stands the lake up. One flat folder on purpose.

## Files

| File | Role |
|---|---|
| `compose.core.yml` | The `core` slice. Joins rcd-corp's network as external. |
| `env.example` | Copy → `infra/.env` (gitignored). `make` does it. |
| `seaweedfs-s3.json` | S3 static identity. Keys must match `.env`. |
| `trino-iceberg.properties` | Trino's Iceberg catalog. Keys via `${ENV:...}`. |
| `bootstrap.py` | Bucket → server bootstrap → warehouse. Idempotent. |
| `spike.py` | Phase 0 gate. Non-zero exit on failure. |
| `wait_for_trino.sh` | Waits for `"starting":false`, not `/v1/info`. |
| `Dockerfile` + `requirements.txt` | Image that runs the two scripts. |

## Shape

```
        ┌─────────── rcd-corp_default (external) ───────────┐
        │                                                   │
 seaweedfs:8333 ◀── data ── trino:8080 ──┐                  │
 seaweedfs:9333 (health)                 │ catalog          │
                                         ▼                  │
                                  lakekeeper:8181           │
                                         │                  │
                                  lakekeeper-pg:5432        │
                                                            │
 bootstrap.py / spike.py  ──────────────────────────────────┘
   (containers, never the host)
```

## Run

```
make rcd-up rcd-generate    # sources first
make core-up                # waits for Trino
make bootstrap              # idempotent
make spike                  # the gate
```

## Three rules

| Rule | Why |
|---|---|
| Never run these from the host | Lakekeeper advertises `http://lakekeeper:8181` in `/v1/config`. Host clients die on DNS. |
| `sts-enabled: false` | SeaweedFS has no STS. `true` fails warehouse creation. |
| `remote-signing-enabled: false` | `true` forces `FsspecFileIO` on every client → needs `s3fs`, breaks the writer. |

> A warehouse keeps the storage profile it was **created** with. `bootstrap.py`
> does not retrofit changes — drop and re-run.
