#!/usr/bin/env bash
# Create the external Docker networks the Compose stacks share (PLAN.md 11.7).
set -euo pipefail

NETWORKS=(rcd-backbone rcd-ingestion rcd-processing rcd-analytics rcd-governance rcd-proxy)

for net in "${NETWORKS[@]}"; do
  if docker network inspect "$net" >/dev/null 2>&1; then
    echo "exists  $net"
  else
    docker network create "$net" >/dev/null
    echo "created $net"
  fi
done
