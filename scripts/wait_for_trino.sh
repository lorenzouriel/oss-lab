#!/usr/bin/env bash
# Wait until Trino can actually serve queries.
#
# /v1/info answers well before Trino is ready; the "starting":false flag is
# the real signal. Lives in a script rather than inline so core-up, CI and the
# spike all wait the same way.
set -euo pipefail

URL="${TRINO_URL:-http://localhost:8080}"
TIMEOUT="${TRINO_WAIT_TIMEOUT:-180}"
deadline=$(( $(date +%s) + TIMEOUT ))

printf 'Waiting for Trino at %s ' "$URL" >&2
while :; do
  if body=$(curl -fsS --max-time 5 "$URL/v1/info" 2>/dev/null); then
    if printf '%s' "$body" | grep -q '"starting":false'; then
      version=$(printf '%s' "$body" | sed -n 's/.*"nodeVersion":{"version":"\([^"]*\)".*/\1/p')
      printf ' ready (version %s)\n' "${version:-unknown}" >&2
      exit 0
    fi
  fi
  if [ "$(date +%s)" -ge "$deadline" ]; then
    printf '\nTimed out after %ss waiting for Trino to finish starting.\n' "$TIMEOUT" >&2
    printf 'Last /v1/info: %s\n' "${body:-<unreachable>}" >&2
    exit 1
  fi
  printf '.' >&2
  sleep 2
done
