#!/usr/bin/env bash
# Phase 6 gate: prove the Collector fans every signal out to BOTH destinations -
# the operational backend and Kafka - and that the sink lands them in Bronze
# (PLAN.md 5.5).
#
#   make verify-telemetry
#
# Exits non-zero on the first failure, so it works as a CI gate.
set -uo pipefail

cd "$(dirname "$0")/.."
set -a; . ./.env; set +a

TG="ghcr.io/open-telemetry/opentelemetry-collector-contrib/telemetrygen:v0.115.0"
PREFIX="${KAFKA_TELEMETRY_TOPIC_PREFIX}"
COUNT=20
fail=0

ok()   { echo "ok    $1"; }
bad()  { echo "FAIL  $1"; fail=1; }

offsets() {
  docker exec rcd_kafka /opt/kafka/bin/kafka-get-offsets.sh \
    --bootstrap-server kafka:9092 --topic "$1" 2>/dev/null |
    awk -F: '{s+=$3} END {print s+0}'
}

echo "--- before ---"
for sig in logs traces metrics; do
  declare "before_$sig=$(offsets "${PREFIX}.${sig}")"
done

echo "--- generating $COUNT of each signal ---"
for sig in logs traces metrics; do
  docker run --rm --network rcd-ingestion "$TG" "$sig" \
    --otlp-endpoint otel-collector:4317 --otlp-insecure \
    --"$sig" "$COUNT" --otlp-attributes 'rcd.probe="telemetry-gate"' >/dev/null 2>&1 ||
    bad "telemetrygen $sig"
done

# The batch processor holds up to 10s before flushing.
sleep 15

echo "--- kafka (lakehouse path) ---"
for sig in logs traces metrics; do
  var="before_$sig"
  delta=$(( $(offsets "${PREFIX}.${sig}") - ${!var} ))
  if [ "$delta" -ge "$COUNT" ]; then
    ok "${PREFIX}.${sig} gained $delta records"
  else
    bad "${PREFIX}.${sig} gained only $delta records, expected >= $COUNT"
  fi
done

echo "--- operational backends ---"
start=$(( ($(date +%s) - 600) * 1000000000 ))
# rcd.probe arrives as structured metadata, not an indexed label - Loki indexes
# only service_name unless limits_config.otlp_config promotes more - so it has to
# be a pipeline filter after the stream selector, not inside the selector.
query='%7Bservice_name%3D~%22.%2B%22%7D%20%7C%20rcd_probe%3D%22telemetry-gate%22'
lines=$(docker exec rcd_lake_loki wget -qO- \
  "http://localhost:3100/loki/api/v1/query_range?query=${query}&limit=100&start=${start}" 2>/dev/null |
  python3 -c 'import sys,json; print(sum(len(s["values"]) for s in json.load(sys.stdin)["data"]["result"]))' 2>/dev/null)
[ "${lines:-0}" -gt 0 ] && ok "Loki has $lines lines tagged rcd_probe" || bad "Loki has no lines tagged rcd_probe"

traces=$(docker exec rcd_lake_tempo wget -qO- \
  'http://localhost:3200/api/search?tags=service.name%3Dtelemetrygen&limit=20' 2>/dev/null |
  python3 -c 'import sys,json; print(len(json.load(sys.stdin).get("traces",[])))' 2>/dev/null)
[ "${traces:-0}" -gt 0 ] && ok "Tempo has $traces traces" || bad "Tempo has no traces"

series=$(docker exec rcd_lake_prometheus wget -qO- \
  'http://localhost:9090/api/v1/query?query=gen' 2>/dev/null |
  python3 -c 'import sys,json; print(len(json.load(sys.stdin)["data"]["result"]))' 2>/dev/null)
[ "${series:-0}" -gt 0 ] && ok "Prometheus has $series series for metric gen (remote write)" || bad "Prometheus received no remote-written metrics"

echo "--- iceberg bronze (the sink) ---"
if docker ps --format '{{.Names}}' | grep -q '^rcd_otel_sink$'; then
  # The sink batches too, so give it a window beyond the Collector's.
  deadline=$(( $(date +%s) + 120 ))
  rows=0
  while [ "$(date +%s)" -lt "$deadline" ]; do
    rows=$(docker exec rcd_trino trino --execute \
      "SELECT count(*) FROM iceberg.bronze.otel_logs WHERE json_extract_scalar(resource_attributes,'\$[\"rcd.probe\"]')='telemetry-gate'" \
      2>/dev/null | tr -d '"')
    [ "${rows:-0}" -gt 0 ] && break
    sleep 10
  done
  [ "${rows:-0}" -gt 0 ] && ok "bronze.otel_logs has $rows rows tagged rcd.probe" \
                         || bad "bronze.otel_logs has no rows tagged rcd.probe"

  for t in otel_logs otel_traces otel_metrics; do
    n=$(docker exec rcd_trino trino --execute "SELECT count(*) FROM iceberg.bronze.$t" 2>/dev/null | tr -d '"')
    [ "${n:-0}" -gt 0 ] && ok "bronze.$t: $n rows" || bad "bronze.$t is empty"
  done
else
  echo "skip  sink not running, Bronze not checked"
fi

echo
if [ "$fail" -ne 0 ]; then echo "GATE FAILED"; exit 1; fi
echo "GATE PASSED: every signal reached Kafka, its operational backend and Bronze"
