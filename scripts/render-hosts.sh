#!/usr/bin/env bash
# Print the hosts-file entries for the development hostnames (PLAN.md 11.6).
# Append them to /etc/hosts on each workstation that reaches the Lakehouse VM.
set -euo pipefail

ENV_FILE="${1:-$(dirname "$0")/../.env}"
[ -f "$ENV_FILE" ] || { echo "no env file at $ENV_FILE" >&2; exit 1; }

# shellcheck disable=SC1090
set -a; . "$ENV_FILE"; set +a

: "${LAKEHOUSE_VM_IP:?set LAKEHOUSE_VM_IP in $ENV_FILE}"
: "${BASE_DOMAIN:=rcd.test}"

for host in traefik storage kafka airflow trino superset metadata grafana; do
  printf '%s\t%s.%s\n' "$LAKEHOUSE_VM_IP" "$host" "$BASE_DOMAIN"
done
