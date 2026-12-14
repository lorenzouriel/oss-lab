"""Consume OTel telemetry from Kafka into Iceberg Bronze.

The one rule that shapes this file (PLAN.md 5.2, 17.2):

    Kafka offsets are committed only AFTER the Iceberg commit returns.

So a crash re-delivers a batch rather than losing it. That makes the sink
at-least-once, not exactly-once: every row carries (_kafka_topic,
_kafka_partition, _kafka_offset), which is the deduplication key Silver uses.
Bronze keeps the duplicates; Silver decides what is authoritative.
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Iterator

import pyarrow as pa
from confluent_kafka import Consumer, KafkaError, TopicPartition
from pyiceberg.schema import Schema
from pyiceberg.types import (
    DoubleType,
    IntegerType,
    LongType,
    NestedField,
    StringType,
    TimestamptzType,
)

sys.path.insert(0, "/opt/ingestion")
from common.iceberg import catalog, ensure_table  # noqa: E402
from telemetry.decode import decode_logs, decode_metrics, decode_traces  # noqa: E402

logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("otel-sink")

PREFIX = os.environ.get("KAFKA_TELEMETRY_TOPIC_PREFIX", "rcd.otel")
BATCH_SIZE = int(os.environ.get("SINK_BATCH_SIZE", "500"))
BATCH_SECONDS = float(os.environ.get("SINK_BATCH_SECONDS", "30"))

# Ingestion metadata stamped on every Bronze row (PLAN.md 4.3). The three Kafka
# coordinates are the dedup key; _batch_id ties a row to the run that wrote it.
_META = [
    NestedField(900, "_source_system", StringType(), required=False),
    NestedField(901, "_source_format", StringType(), required=False),
    NestedField(902, "_ingested_at", TimestamptzType(), required=False),
    NestedField(903, "_batch_id", StringType(), required=False),
    NestedField(904, "_kafka_topic", StringType(), required=False),
    NestedField(905, "_kafka_partition", IntegerType(), required=False),
    NestedField(906, "_kafka_offset", LongType(), required=False),
]

_META_ARROW = [
    pa.field("_source_system", pa.string()),
    pa.field("_source_format", pa.string()),
    pa.field("_ingested_at", pa.timestamp("us", tz="UTC")),
    pa.field("_batch_id", pa.string()),
    pa.field("_kafka_topic", pa.string()),
    pa.field("_kafka_partition", pa.int32()),
    pa.field("_kafka_offset", pa.int64()),
]


def _signal(fields: list[NestedField], arrow: list[pa.Field]) -> tuple[Schema, pa.Schema]:
    return Schema(*fields, *_META), pa.schema([*arrow, *_META_ARROW])


LOGS_SCHEMA, LOGS_ARROW = _signal(
    [
        NestedField(1, "time_unix_nano", LongType(), required=False),
        NestedField(2, "observed_time_unix_nano", LongType(), required=False),
        NestedField(3, "severity_number", IntegerType(), required=False),
        NestedField(4, "severity_text", StringType(), required=False),
        NestedField(5, "body", StringType(), required=False),
        NestedField(6, "trace_id", StringType(), required=False),
        NestedField(7, "span_id", StringType(), required=False),
        NestedField(8, "scope_name", StringType(), required=False),
        NestedField(9, "resource_attributes", StringType(), required=False),
        NestedField(10, "log_attributes", StringType(), required=False),
    ],
    [
        pa.field("time_unix_nano", pa.int64()),
        pa.field("observed_time_unix_nano", pa.int64()),
        pa.field("severity_number", pa.int32()),
        pa.field("severity_text", pa.string()),
        pa.field("body", pa.string()),
        pa.field("trace_id", pa.string()),
        pa.field("span_id", pa.string()),
        pa.field("scope_name", pa.string()),
        pa.field("resource_attributes", pa.string()),
        pa.field("log_attributes", pa.string()),
    ],
)

TRACES_SCHEMA, TRACES_ARROW = _signal(
    [
        NestedField(1, "trace_id", StringType(), required=False),
        NestedField(2, "span_id", StringType(), required=False),
        NestedField(3, "parent_span_id", StringType(), required=False),
        NestedField(4, "name", StringType(), required=False),
        NestedField(5, "kind", IntegerType(), required=False),
        NestedField(6, "start_time_unix_nano", LongType(), required=False),
        NestedField(7, "end_time_unix_nano", LongType(), required=False),
        NestedField(8, "status_code", IntegerType(), required=False),
        NestedField(9, "status_message", StringType(), required=False),
        NestedField(10, "scope_name", StringType(), required=False),
        NestedField(11, "resource_attributes", StringType(), required=False),
        NestedField(12, "span_attributes", StringType(), required=False),
    ],
    [
        pa.field("trace_id", pa.string()),
        pa.field("span_id", pa.string()),
        pa.field("parent_span_id", pa.string()),
        pa.field("name", pa.string()),
        pa.field("kind", pa.int32()),
        pa.field("start_time_unix_nano", pa.int64()),
        pa.field("end_time_unix_nano", pa.int64()),
        pa.field("status_code", pa.int32()),
        pa.field("status_message", pa.string()),
        pa.field("scope_name", pa.string()),
        pa.field("resource_attributes", pa.string()),
        pa.field("span_attributes", pa.string()),
    ],
)

METRICS_SCHEMA, METRICS_ARROW = _signal(
    [
        NestedField(1, "metric_name", StringType(), required=False),
        NestedField(2, "description", StringType(), required=False),
        NestedField(3, "unit", StringType(), required=False),
        NestedField(4, "data_type", StringType(), required=False),
        NestedField(5, "start_time_unix_nano", LongType(), required=False),
        NestedField(6, "time_unix_nano", LongType(), required=False),
        NestedField(7, "value_double", DoubleType(), required=False),
        NestedField(8, "value_int", LongType(), required=False),
        NestedField(9, "scope_name", StringType(), required=False),
        NestedField(10, "resource_attributes", StringType(), required=False),
        NestedField(11, "data_point_attributes", StringType(), required=False),
    ],
    [
        pa.field("metric_name", pa.string()),
        pa.field("description", pa.string()),
        pa.field("unit", pa.string()),
        pa.field("data_type", pa.string()),
        pa.field("start_time_unix_nano", pa.int64()),
        pa.field("time_unix_nano", pa.int64()),
        pa.field("value_double", pa.float64()),
        pa.field("value_int", pa.int64()),
        pa.field("scope_name", pa.string()),
        pa.field("resource_attributes", pa.string()),
        pa.field("data_point_attributes", pa.string()),
    ],
)

Signal = tuple[str, str, Schema, pa.Schema, Callable[[bytes], Iterator[dict[str, Any]]]]

SIGNALS: list[Signal] = [
    (f"{PREFIX}.logs", "otel_logs", LOGS_SCHEMA, LOGS_ARROW, decode_logs),
    (f"{PREFIX}.traces", "otel_traces", TRACES_SCHEMA, TRACES_ARROW, decode_traces),
    (f"{PREFIX}.metrics", "otel_metrics", METRICS_SCHEMA, METRICS_ARROW, decode_metrics),
]

_running = True


def _stop(signum, _frame):
    global _running
    log.info("signal %s received, finishing the current batch", signum)
    _running = False


def main() -> int:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    cat = catalog()
    by_topic = {
        topic: (ensure_table(cat, table, schema), arrow, decoder)
        for topic, table, schema, arrow, decoder in SIGNALS
    }
    log.info("bronze tables ready: %s", ", ".join(t for _, t, *_ in SIGNALS))

    consumer = Consumer(
        {
            "bootstrap.servers": os.environ["KAFKA_BOOTSTRAP_SERVERS"],
            "group.id": os.environ.get("SINK_CONSUMER_GROUP", "rcd-otel-sink"),
            "auto.offset.reset": "earliest",
            # The whole point: nothing is committed until Iceberg has the data.
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe(list(by_topic))

    while _running:
        msgs = consumer.consume(num_messages=BATCH_SIZE, timeout=BATCH_SECONDS)
        if not msgs:
            continue

        rows: dict[str, list[dict[str, Any]]] = {t: [] for t in by_topic}
        failed = False
        for m in msgs:
            if m.error():
                if m.error().code() == KafkaError._PARTITION_EOF:
                    continue
                log.error("kafka error: %s", m.error())
                failed = True
                break
            _, _, decoder = by_topic[m.topic()]
            meta = {
                "_source_system": "otel",
                "_source_format": "otlp_proto",
                "_kafka_topic": m.topic(),
                "_kafka_partition": m.partition(),
                "_kafka_offset": m.offset(),
            }
            try:
                for row in decoder(m.value()):
                    rows[m.topic()].append({**row, **meta})
            except Exception:
                log.exception("undecodable message at %s[%s]@%s", m.topic(), m.partition(), m.offset())
                failed = True
                break

        if failed:
            _rewind(consumer, msgs)
            continue

        batch_id = str(uuid.uuid4())
        ingested_at = datetime.now(timezone.utc)
        written = 0
        try:
            for topic, batch in rows.items():
                if not batch:
                    continue
                table, arrow_schema, _ = by_topic[topic]
                for row in batch:
                    row["_batch_id"] = batch_id
                    row["_ingested_at"] = ingested_at
                table.append(pa.Table.from_pylist(batch, schema=arrow_schema))
                written += len(batch)
        except Exception:
            # Nothing is committed, so Kafka will hand these messages back.
            log.exception("iceberg commit failed, rewinding to the last committed offsets")
            _rewind(consumer, msgs)
            continue

        # Only now is it safe to move the offsets forward.
        consumer.commit(asynchronous=False)
        log.info("committed batch %s: %s rows from %s messages", batch_id, written, len(msgs))

    consumer.close()
    log.info("stopped")
    return 0


def _rewind(consumer: Consumer, msgs: list) -> None:
    """Return to the last committed offset for every partition in this batch, so
    a retry re-reads it instead of skipping it."""
    partitions = {(m.topic(), m.partition()) for m in msgs if not m.error()}
    for topic, partition in partitions:
        tp = TopicPartition(topic, partition)
        committed = consumer.committed([tp], timeout=10)
        if committed and committed[0].offset >= 0:
            consumer.seek(committed[0])


if __name__ == "__main__":
    raise SystemExit(main())
