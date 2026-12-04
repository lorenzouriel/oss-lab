# Trino Memory and Spill

> **Purpose**: Memory properties and invariants, JVM sizing rule, derived single-node numbers, legacy spill, OOM diagnosis
> **Confidence**: 0.90
> **MCP Validated**: 2026-12-03

## Overview

Documented memory guidance is a sizing rule and two invariants. The specific heap numbers below for an 8 GB or 16 GB container are **derived arithmetic from those rules, not quoted guidance**; tune by measurement. Spill-to-disk is called "a legacy functionality of Trino" by the docs, which point to fault-tolerant execution; do not treat spill as the primary answer to memory pressure.

## Properties

| Property | Default | Meaning |
|----------|---------|---------|
| `query.max-memory-per-node` | 30% of max heap | Max user memory for a query on a worker; query is killed when hit |
| `query.max-memory` | `20GB` | Max user memory across the cluster |
| `query.max-total-memory` | `query.max-memory * 2` | Across the cluster, including revocable memory |
| `memory.heap-headroom-per-node` | 30% of max heap | Heap set aside for allocations Trino does not track |
| `query.max-run-time` | `100d` | Session `query_max_run_time` |

The three `query.max-*memory*` properties "do not apply for queries with task level retries enabled (`retry-policy=TASK`)".

**Invariants (docs warning boxes):**
1. `query.max-memory-per-node` + `memory.heap-headroom-per-node` must be less than the JVM max heap.
2. `query.max-total-memory` must be greater than `query.max-memory`.

## JVM Sizing

Docs: set `-Xmx` to "70 to 85 percent of the total available memory"; e.g. 64GB nodes -> `-Xmx54G`. The remainder must cover the OS, other services and off-heap memory. The docs' starter `jvm.config` includes `-Xmx16G`, `-XX:InitialRAMPercentage=80`, `-XX:MaxRAMPercentage=80`, `-XX:+ExitOnOutOfMemoryError`, `-XX:+HeapDumpOnOutOfMemoryError`.

## Derived Single-Node Sizing (NOT quoted guidance)

```properties
# ============================================================
# DERIVED: 8 GB container, shared with object store/catalog
# -Xmx5G  (~65%, below the 70-85% rule to leave room for co-located services)
# ============================================================
query.max-memory-per-node=2GB        # 2 + 1 = 3GB < 5GB heap (invariant 1)
memory.heap-headroom-per-node=1GB
query.max-memory=2GB                 # single node: cluster limit == node limit
query.max-total-memory=4GB           # > query.max-memory (invariant 2)

# ============================================================
# DERIVED: 16 GB container
# -Xmx11G
# ============================================================
query.max-memory-per-node=5GB        # 5 + 3 = 8GB < 11GB
memory.heap-headroom-per-node=3GB
query.max-memory=5GB
query.max-total-memory=10GB
```

The default `query.max-memory=20GB` exceeds a laptop heap, so the cluster limit never fires and only the per-node limit guards. Setting it explicitly makes failures legible. A lowered `query.max-run-time` (minutes) is a cheap guard against a runaway federated join.

## Spill (legacy)

> "The spill to disk feature and implementation are a legacy functionality of Trino. Consider using Fault-tolerant execution with the task retry policy and a configured Exchange manager."

| Property | Default |
|----------|---------|
| `spill-enabled` | `false` (supports aggregations, joins inner/outer, sorting, window functions; does not reduce memory for other join types) |
| `spiller-spill-path` | none; **must be set when spilling is enabled** |
| `max-spill-per-node` / `query-max-spill-per-node` | `100GB` each |
| `spill-compression-codec` | `NONE` (`LZ4`, `ZSTD`) |

Warnings from the docs: do not spill to system drives; **never the drive holding JVM logs** (disk overuse can pause the JVM and fail queries). Spill "does not guarantee" memory-heavy queries succeed, and may slow a query "by orders of magnitude". Mechanism: revocable memory is revoked by the memory manager and intermediate data goes to disk.

```properties
# ============================================================
# If enabling spill anyway (lab values)
# ============================================================
spill-enabled=true
spiller-spill-path=/var/lib/trino/spill   # dedicated volume, NOT the log/system drive
max-spill-per-node=20GB
query-max-spill-per-node=10GB
spill-compression-codec=ZSTD
```

## Diagnosing OOM

1. Is `query.max-memory-per-node` the limit hit ("killed")? Check heap vs invariants above.
2. Is a federated join pulling a large remote scan? See [federation](federation.md).
3. Enable spill only as a stopgap; prefer fault-tolerant execution (`retry-policy=TASK` with an exchange manager; its configuration is not covered by the notes - unverified here).

## Common Mistakes

### Wrong

```properties
# with -Xmx10G
query.max-memory-per-node=8GB
memory.heap-headroom-per-node=4GB     # 8 + 4 = 12GB > 10GB heap: violates invariant 1
spill-enabled=true                    # no spiller-spill-path set
```

### Correct

```properties
# per-node + headroom strictly less than -Xmx; spill path on a dedicated volume
spiller-spill-path=/var/lib/trino/spill
```

## Related

- [architecture](architecture.md)
- [federation](federation.md)
