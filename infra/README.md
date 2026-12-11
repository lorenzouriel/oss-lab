# `infra/`

Everything that stands the lake up. Compose and docker at the root, the rest
in two sub-folders.

## Layout

```
infra/
├── compose.core.yml      the core slice
├── Dockerfile            the tooling image
├── requirements.txt      its deps
├── env.example           copy → .env (gitignored)
├── config/               files mounted into containers
│   ├── seaweedfs-s3.json
│   └── trino-iceberg.properties
└── scripts/              what runs in the tooling image
    ├── bootstrap.py
    ├── spike.py
    └── wait_for_trino.sh
```

| File | Role |
|---|---|
| `compose.core.yml` | Joins rcd-corp's network as external. |
| `env.example` | `make` copies it to `infra/.env`. |
| `config/seaweedfs-s3.json` | S3 static identity. Keys must match `.env`. |
| `config/trino-iceberg.properties` | Trino's Iceberg catalog. Keys via `${ENV:...}`. |
| `scripts/bootstrap.py` | Bucket → server bootstrap → warehouse. Idempotent. |
| `scripts/spike.py` | Phase 0 gate. Non-zero exit on failure. |
| `scripts/wait_for_trino.sh` | Waits for `"starting":false`, not `/v1/info`. |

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
 scripts/ in the tooling image ─────────────────────────────┘
   (containers, never the host)
```

## Run

```
make rcd-up rcd-generate    # sources first
make core-up                # waits for Trino
make bootstrap              # idempotent
make spike                  # the gate
```

## Four rules

| Rule | Why |
|---|---|
| Never run the scripts from the host | Lakekeeper advertises `http://lakekeeper:8181` in `/v1/config`. Host clients die on DNS. |
| `sts-enabled: false` | SeaweedFS has no STS. `true` fails warehouse creation. |
| `remote-signing-enabled: false` | `true` forces `FsspecFileIO` on every client → needs `s3fs`, breaks the writer. |
| SeaweedFS **≥ 4.x** | 3.80 stores `aws-chunked` uploads with their HTTP chunk framing intact. The manifest Avro starts `706\r`, not `Obj\x01`, and nothing can read it. |

> A warehouse keeps the storage profile it was **created** with. `bootstrap.py`
> does not retrofit changes — drop and re-run.
