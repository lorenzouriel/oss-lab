#!/usr/bin/env bash
# Check that the VM can host the stacks before Phase 1 (PLAN.md 11.3, 18).
set -uo pipefail

fail=0
check() { if "${@:2}" >/dev/null 2>&1; then echo "ok    $1"; else echo "FAIL  $1"; fail=1; fi; }

check "docker engine"   docker info
check "compose plugin"  docker compose version
check ".env present"    test -f "$(dirname "$0")/../.env"

echo "----"
echo "cpus:   $(nproc)"
echo "memory: $(free -h | awk '/^Mem:/ {print $2}')"
echo "disk:   $(df -h --output=avail / | tail -1 | tr -d ' ') free on /"
# The containers see Docker's own VM, which can be far smaller than the host.
echo "docker memory: $(docker info --format '{{.MemTotal}}' 2>/dev/null | awk '{printf "%.2f GiB", $1/1073741824}')"

exit "$fail"
