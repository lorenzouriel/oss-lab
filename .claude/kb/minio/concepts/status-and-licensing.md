# MinIO Status and Licensing

> **Purpose**: Two separate findings (licence CLEAN, maintenance BROKEN), supply-chain facts, Console nuance, alternatives
> **Confidence**: 0.93
> **MCP Validated**: 2026-12-03

## Overview

"The licence is clean" and "the project is dead" are **two separate findings**. Write-ups get this wrong in both directions: some claim MinIO went proprietary (false, no relicensing happened), others treat it as healthy open source (also false, the repository is archived). Evidence tiers: LICENSE and README are `[P-CODE]`, release notes `[P-REL]`, registry probes `[P-EMP]` (run 2026-12-03 with validated controls), press `[SEC]` (never load-bearing). This lab has switched to SeaweedFS; this file is decision support, not a recommendation to use MinIO.

## Finding 1: Licence - CLEAN (PASS)

- `LICENSE` opens verbatim *"GNU AFFERO GENERAL PUBLIC LICENSE / Version 3, 19 November 2007"* `[P-CODE]`.
- README: *"MinIO source is licensed under the GNU AGPLv3"*; docs are CC BY 4.0 `[P-CODE]`.
- AGPL-3.0 is OSI-approved; one licence across the whole tree.
- **No relicensing to BUSL, SSPL or Elastic ever happened.** The 2025-2026 changes were not licence changes.
- A licence audit asking "is this OSI-approved open source?" gets a clean **PASS**.

## Finding 2: Maintenance and supply chain - BROKEN (FAIL)

| Fact | Evidence |
|------|----------|
| `minio/minio` archived 2026-04-25, read-only. README: **"THIS REPOSITORY IS NO LONGER MAINTAINED."** | `[P-CODE]` README |
| `minio/mc` also archived (last release `RELEASE.2025-08-13T08-35-41Z`) | `[P-CODE]` |
| *"The MinIO community edition is now distributed as source code only."* / *"We will no longer provide pre-compiled binary releases for the community version."* | `[P-CODE]` README |
| Docker Hub `minio/minio` and `minio/mc`: **404** | `[P-EMP]` |
| quay.io `minio/minio` and `minio/mc`: **401** (no longer public) | `[P-EMP]` |
| `dl.min.io` server and mc binaries: **410 Gone** | `[P-EMP]` |
| Community docs gone: `docs.min.io/community/...` and `min.io/docs/minio/linux\|container/...` all **301** into `docs.min.io/aistor/...` (proprietary product) | `[P-EMP]` |
| Last release `RELEASE.2025-10-15T17-29-55Z`; notes say *"please clone the source and build the latest container."* | `[P-REL]` |
| Only maintained successor is **AIStor**, not AGPL ("AIStor Free" is a free licence, not an open-source one) | `[P-CODE]` README |

Control repos (`library/alpine`, `bitnami/minio`, `quay.io/minio/operator`, `quay.io/minio/warp`) returned 200, so the probe method is valid. "Upgrade MinIO" now means "stop using open source."

**Consequence:** you cannot pin and pull `minio/minio:RELEASE.*`; building from archived source is the only route. A licence-only audit passes; a supply-chain audit fails. Report both, never one verdict.

Build traps (`[P-CODE]`): `Dockerfile.release` downloads from `dl.min.io` (now 410), so only the plain root `Dockerfile` works. The archived compose example pins `quay.io/minio/minio:RELEASE.2025-09-06T17-38-46Z`, which does not pull.

Not established: the exact dates images were pulled (press dates conflict, so treated as unestablished); whether any MinIO-published image tag is pullable anywhere (`quay.io/minio/aistor/*` exists but is gated). Third-party rebuilds exist `[SEC]`, each with its own trust story.

## Console: deprecated and moved, not removed

`RELEASE.2025-05-24T17-08-30Z` (titled "Breaking Release") `[P-REL]`: embedded Console deprecated and moved to `minio/object-browser`; **external LDAP/OIDC login removed** (now AIStor); STS APIs keep working. But `go.mod` at archived master still requires `minio/console`, and it works for local credentials (empirically `loginStrategy: "form"`) `[P-CODE]`/`[P-EMP]`. Press claims that admin features were paywalled are `[SEC]`. Do not let tooling depend on the Console.

## Alternatives (licences anchored on each project's own repo)

| Project | Licence | Notes |
|---------|---------|-------|
| **SeaweedFS** | Apache-2.0 | Claims versioning, object lock, conditional reads and writes (does not name `If-None-Match`). DuckDB's own Iceberg docs use it as their worked S3-compatible example. Strongest replacement; this lab's choice |
| **Garage** | AGPL-3.0 | Own table: path-style and virtual-host both supported; **no versioning, no object lock**; conditional writes **not documented** (risky for Iceberg commits). Not a licence upgrade |
| **Ceph RGW** | LGPL-2.1 or 3.0 (dual, some GPL headers) | Disproportionate for one container; feature matrix not verified |
| **Apache Ozone** | Apache-2.0 | Disproportionate for one container; S3 coverage for Iceberg commits unverified |

**Honesty note:** general searches for "best S3 store for Iceberg" returned only self-contradictory SEO blog-farm content `[SEC]` (even on whether SeaweedFS has object lock). Cells above rest on the projects' own repos and docs; unverified cells stay unverified. The real open question for any replacement is **empirical conditional-write and Iceberg-commit testing**.

## Quick Reference

| Question | Answer |
|----------|--------|
| OSI-approved licence? | Yes, AGPL-3.0 |
| Relicensed to BUSL/SSPL? | No |
| Maintained? | No, archived 2026-04-25 |
| Pullable official image? | No (404/401/410) |
| Build from source? | Yes, root `Dockerfile` only |
| Upgrade path | AIStor, not AGPL |

## Common Mistakes

### Wrong

```text
"MinIO went proprietary / changed to BUSL."     # no relicensing happened
"MinIO is AGPL, so it is fine to depend on."    # archived, no images, no docs
image: minio/minio:RELEASE.2025-10-15T17-29-55Z # does not pull
```

### Correct

```text
Licence: AGPL-3.0, PASS.  Supply chain: archived, FAIL.  State both.
image: local/minio:RELEASE.2025-10-15T17-29-55Z  # built from source
```

## Related

- [s3-compatibility](s3-compatibility.md)
- [engine-s3-config](../patterns/engine-s3-config.md)
- [seaweedfs](../../seaweedfs/index.md)
