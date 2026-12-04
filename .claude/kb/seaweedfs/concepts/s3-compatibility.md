# SeaweedFS S3 Compatibility

> **Purpose**: Conditional writes (Iceberg commit safety), versioning, object lock, path-style, region, multipart ETags
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-04

## Overview

All behavioural claims below were traced in Go source at **release tag 4.56**. Conditional writes are the headline: they are what makes SeaweedFS safe as an Iceberg warehouse. Evidence tier is **source-traced, not empirically run**; that is why confidence is 0.90 and not higher.

## Conditional Writes: VERIFIED (the headline)

`If-None-Match: *` on PutObject is honoured, enforced **atomically**, and returns **HTTP 412 `PreconditionFailed`** on conflict. It is **not** best-effort read-then-write: the condition is a first-class protobuf primitive (`filer_pb.WriteCondition`) evaluated by the metadata layer under an **exclusive per-path lock**.

| # | Step (all @ 4.56) | Source |
|---|-------------------|--------|
| 1 | `If-None-Match: *` becomes `WriteCondition_IF_NOT_EXISTS` | `weed/s3api/s3api_object_routed_write.go:106-107` |
| 2 | Clause rides in `CreateEntryRequest.Condition` | `weed/s3api/s3api_object_handlers_put.go` |
| 3 | Filer sees `conditionIsSet()`, routes to the entry's **ring-owner** filer so one lock arbitrates cluster-wide | `weed/server/filer_grpc_server.go:232-238` |
| 4 | Owner takes an exclusive per-path lock | `filer_grpc_server.go:287` |
| 5 | Under the lock: `FindEntry`, then `writeConditionSatisfied` | `filer_grpc_server.go:300-325` |
| 6 | `IF_NOT_EXISTS` returns `!exists` | `weed/server/filer_grpc_server_condition.go:42-43` |
| 7 | Loser gets `FilerError_PRECONDITION_FAILED`, mapped to `ErrPreconditionFailed`, HTTP **412** | `weed/s3api/s3err/s3api_errors.go:616-620` |

**Wired into:** PutObject, **CompleteMultipartUpload** (`filer_multipart.go:705`; the condition rides the commit transaction, so create-if-absent survives multipart), and CopyObject (confirmed by grep only, not line-traced). DeleteObject honours **If-Match only** (matches AWS). GET/HEAD have read-side preconditions.

**Quality signals:** RFC 7232 precedence is correct; delete markers normalize to "absent" (correct S3); unknown clause kinds **fail closed**; an unparseable retention deadline fails safe (write blocked); dedicated regression tests exist at 4.56 (`s3api_object_handlers_conditional_write_test.go` and others). A distinct `ErrConditionalRequestConflict` also exists.

**Single node:** the ring owner is always the one filer, so the hardest case (cross-filer arbitration) is trivially satisfied. Cost: conditional PUTs take an exclusive lock and cannot fail over, so they are costlier than plain writes (reasoned from source; irrelevant at lab scale).

### Honest caveat and the test to run

This is **source-traced, not empirically run**. Open issue-tracker bugs would not show up in a source read. Convert it to observed behaviour with the two-PUT test:

```bash
# ====== Run once after first boot: second PUT MUST be 412 ======
aws --endpoint-url http://127.0.0.1:8333 s3api put-object --bucket lakehouse --key t/x --body /etc/hostname --if-none-match '*'
aws --endpoint-url http://127.0.0.1:8333 s3api put-object --bucket lakehouse --key t/x --body /etc/hostname --if-none-match '*'
# expect: PreconditionFailed (412) on the second call
```

## Versioning and Object Lock: SUPPORTED

**"SeaweedFS has no object lock / no versioning" is FALSE at 4.56.** Third-party blog claims to the contrary are wrong or stale; the prior MinIO research found this topic reported inconsistently by SEO content.

- **Versioning:** Get/PutBucketVersioning routes plus 10 implementation/test files. Enabled, Suspended and delete markers; versions live in `.versions/` directories, drained by a background reconciler (cleanup is eventually consistent). **Recommendation (reasoned, not a doc quote): leave it off on the Iceberg bucket**; Iceberg does not need it.
- **Object lock:** full surface (bucket `ObjectLockConfiguration`, per-object `Retention`, `LegalHold`), **GOVERNANCE and COMPLIANCE** modes. `enforceObjectLockProtections` runs on delete and batch-delete paths; governance bypass needs the header **and** the `s3:BypassGovernanceRetention` IAM action; filer-level enforcement under the path lock via `IF_EXTENDED_TIME_ELAPSED`. Not needed by the lab.

## Addressing, Region, Multipart

- **Path-style is the default**; virtual-host is opt-in via `-s3.domainName` (default empty). Leave unset.
- **Region is accepted, never validated**: read from the client's own SigV4 scope; no server-side region or allowlist. DuckDB's guide independently says SeaweedFS does not require a region. Use `us-east-1` everywhere.
- **Multipart ETags** follow S3's `<md5-of-part-md5s>-<N>` exactly (`filer_multipart.go:2033`); no Iceberg-visible ETag incompatibility found. Composite `x-amz-checksum-*` CRC support is also present.
- **API surface** (from route registrations): object CRUD, multi-delete, multipart, ListObjects v1/v2, ListObjectVersions, tagging, ACL, bucket policy, CORS, quota (SeaweedFS extension), SSE, embedded IAM and STS.

## Not Established

No first-party statement of documented S3 gaps was read (wiki and `weed/s3api/README.txt` not fetched). `mc` against SeaweedFS is untested. Trino does not compatibility-test SeaweedFS (only AWS S3 and MinIO).

## Quick Reference

| Question | Answer |
|----------|--------|
| `If-None-Match: *` | Honoured, atomic, 412 on conflict |
| Versioning / object lock | Both supported (leave versioning off) |
| Addressing | Path-style default |
| Region | Never validated |
| Multipart ETag | `<md5>-<N>` |

## Common Mistakes

### Wrong

```text
"SeaweedFS lacks object lock, so it cannot replace MinIO."
"Conditional writes are best-effort, so Iceberg commits are unsafe."
```

### Correct

```text
Object lock and versioning exist; conditional create is atomic under a path lock.
Verify with the two-PUT test rather than trusting either claim.
```

## Related

- [architecture](architecture.md)
- [engine-s3-config](../patterns/engine-s3-config.md)
- [minio s3-compatibility](../../minio/concepts/s3-compatibility.md)
- [iceberg-v3](../../lakehouse/concepts/iceberg-v3.md)
