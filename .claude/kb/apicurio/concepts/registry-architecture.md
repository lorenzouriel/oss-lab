# Registry Architecture

> **Purpose**: Apicurio data model, API surfaces 2.x vs 3.x, images, storage, env vars, ports, rules, licence
> **Confidence**: 0.95
> **MCP Validated**: 2026-12-03

## Overview

Apicurio Registry is Apache-2.0 (single LICENSE at repo root). Current release is 3.3.6 (2026-11-27); 3.3.x is GA. 3.x changed the native API version, container images, env var prefix, UI packaging and serde defaults relative to 2.x (last line 2.6.x). Facts below were read from source and docs at `main` (3.4.0-SNAPSHOT) or `2.6.x` and may drift slightly from 3.3.6.

## Data Model

| Term | Meaning |
|------|---------|
| Group | Named namespace; artifacts without one go in `default` |
| Artifact | Identified by `groupId` + `artifactId`; container of versions |
| Version | Immutable snapshot; gets a unique numeric `globalId` |
| Content | Deduplicated: identical content shares one `contentId` |
| Branch | Ordered sequence of versions in an artifact (3.x) |

`globalId` vs `contentId` is the load-bearing distinction for Flink interop (see [confluent-compatibility](confluent-compatibility.md)).

## API Surfaces

| Surface | 2.6.x | 3.x |
|---------|-------|-----|
| Core API v1 | yes | removed |
| Core API v2 | primary | compatibility only |
| Core API v3 | no | primary |
| ccompat v6 | yes (deprecated) | removed |
| ccompat v7 | yes | yes |
| ccompat v8 | no | yes |
| UI in same app (`/ui`) | yes | no, separate container |

The 3.x client auto-detects v2 vs v3 from the URL (`apicurio.registry.url.version` overrides, e.g. behind a rewriting proxy). v8 exists as an API (package and OpenAPI spec), though `main`'s `web.xml` API-docs registration lists only v7.

## Images, Storage, Operations (3.x)

```yaml
# ============================================
# Minimal 3.x compose (Postgres storage)
# ============================================
services:
  apicurio:
    image: apicurio/apicurio-registry:3.3.6
    environment:
      APICURIO_STORAGE_KIND: "sql"
      APICURIO_STORAGE_SQL_KIND: "postgresql"
      APICURIO_DATASOURCE_URL: "jdbc:postgresql://postgres:5432/apicurio"
      APICURIO_DATASOURCE_USERNAME: "apicurio"
      APICURIO_DATASOURCE_PASSWORD: "apicurio"
    ports: ["8080:8080"]
    healthcheck:
      test: ["CMD-SHELL", "curl -sf http://localhost:9000/health/ready > /dev/null"]
      interval: 5s
      timeout: 5s
      retries: 60
  apicurio-ui:
    image: apicurio/apicurio-registry-ui:3.3.6
    environment:
      REGISTRY_API_URL: "http://localhost:8080/apis/registry/v3"
    ports: ["8888:8080"]
```

- All storage variants share one image: "in contrast to the separate container images used by Registry 2.x".
- `APICURIO_STORAGE_KIND`: unset = in-memory; `sql` (needs `APICURIO_STORAGE_SQL_KIND`: postgresql, mysql, h2); `kafkasql` (needs `APICURIO_KAFKASQL_BOOTSTRAP_SERVERS`). gitops/kubernetesops kinds: UNVERIFIED.
- Env prefix `REGISTRY_*` became `APICURIO_*`; 3.x ignores 2.x names (e.g. `REGISTRY_DATASOURCE_*`).
- App port 8080, management port 9000.

## Rules

Four rule types: `VALIDITY`, `COMPATIBILITY`, `INTEGRITY`, `GOVERNANCE` (3.x; checks data-contract metadata). Precedence: artifact -> group -> global -> default global, per rule type; set `NONE` to disable an inherited rule. Violations return HTTP 400 on 3.x (409 with `apicurio.rest.legacy-error-codes.enabled=true`). Compatibility levels: `NONE`, `BACKWARD`, `BACKWARD_TRANSITIVE`, `FORWARD`, `FORWARD_TRANSITIVE`, `FULL`, `FULL_TRANSITIVE`. `VALIDITY` levels and the full artifact-type list: UNVERIFIED (only `AVRO` confirmed).

## Quick Reference

| Question | Answer |
|----------|--------|
| Licence | Apache-2.0 |
| Native API on 3.x | `/apis/registry/v3` |
| Health | `:9000/health/ready` |
| Image count on 3.x | 1 backend + 1 UI |

## Common Mistakes

### Wrong

```bash
curl http://apicurio:8080/health/ready        # health is not on 8080
docker run apicurio/apicurio-registry-sql:3.3.6   # 2.x image naming
# REGISTRY_DATASOURCE_URL=...                 # 2.x env name, ignored on 3.x
```

### Correct

```bash
curl http://apicurio:9000/health/ready
docker run -e APICURIO_STORAGE_KIND=sql apicurio/apicurio-registry:3.3.6
```

## Related

- [confluent-compatibility](confluent-compatibility.md)
- [../patterns/debezium-avro.md](../patterns/debezium-avro.md)
- [../../streaming/concepts/kafka-fundamentals.md](../../streaming/concepts/kafka-fundamentals.md)
