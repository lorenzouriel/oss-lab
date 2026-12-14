"""Decode otlp_proto Kafka payloads into flat rows for Iceberg Bronze.

The Collector writes `otlp_proto`, so the original resource attributes, event
attributes, timestamps and scope survive the transport (PLAN.md 5.5). Attributes
stay as JSON strings rather than being exploded into columns: Bronze keeps the
source shape, and Silver decides what to promote.
"""
from __future__ import annotations

import json
from typing import Any, Iterator

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest


def _attrs(attributes: Any) -> str:
    out: dict[str, Any] = {}
    for kv in attributes:
        v = kv.value
        which = v.WhichOneof("value")
        if which == "string_value":
            out[kv.key] = v.string_value
        elif which == "int_value":
            out[kv.key] = v.int_value
        elif which == "double_value":
            out[kv.key] = v.double_value
        elif which == "bool_value":
            out[kv.key] = v.bool_value
        elif which is not None:
            # arrays, kvlists and bytes: keep the text form rather than drop it
            out[kv.key] = str(getattr(v, which))
    return json.dumps(out, sort_keys=True)


def _body(body: Any) -> str:
    which = body.WhichOneof("value")
    if which is None:
        return ""
    if which == "string_value":
        return body.string_value
    return str(getattr(body, which))


def decode_logs(payload: bytes) -> Iterator[dict[str, Any]]:
    req = ExportLogsServiceRequest()
    req.ParseFromString(payload)
    for rl in req.resource_logs:
        resource = _attrs(rl.resource.attributes)
        for sl in rl.scope_logs:
            for rec in sl.log_records:
                yield {
                    "time_unix_nano": rec.time_unix_nano,
                    "observed_time_unix_nano": rec.observed_time_unix_nano,
                    "severity_number": int(rec.severity_number),
                    "severity_text": rec.severity_text,
                    "body": _body(rec.body),
                    "trace_id": rec.trace_id.hex(),
                    "span_id": rec.span_id.hex(),
                    "scope_name": sl.scope.name,
                    "resource_attributes": resource,
                    "log_attributes": _attrs(rec.attributes),
                }


def decode_traces(payload: bytes) -> Iterator[dict[str, Any]]:
    req = ExportTraceServiceRequest()
    req.ParseFromString(payload)
    for rs in req.resource_spans:
        resource = _attrs(rs.resource.attributes)
        for ss in rs.scope_spans:
            for span in ss.spans:
                yield {
                    "trace_id": span.trace_id.hex(),
                    "span_id": span.span_id.hex(),
                    "parent_span_id": span.parent_span_id.hex(),
                    "name": span.name,
                    "kind": int(span.kind),
                    "start_time_unix_nano": span.start_time_unix_nano,
                    "end_time_unix_nano": span.end_time_unix_nano,
                    "status_code": int(span.status.code),
                    "status_message": span.status.message,
                    "scope_name": ss.scope.name,
                    "resource_attributes": resource,
                    "span_attributes": _attrs(span.attributes),
                }


def decode_metrics(payload: bytes) -> Iterator[dict[str, Any]]:
    """One row per data point. Histograms keep their count and sum only; the
    buckets stay in `data_point_attributes` territory for Silver to handle if a
    histogram ever matters here."""
    req = ExportMetricsServiceRequest()
    req.ParseFromString(payload)
    for rm in req.resource_metrics:
        resource = _attrs(rm.resource.attributes)
        for sm in rm.scope_metrics:
            for metric in sm.metrics:
                kind = metric.WhichOneof("data")
                points = []
                if kind == "gauge":
                    points = [("gauge", p) for p in metric.gauge.data_points]
                elif kind == "sum":
                    points = [("sum", p) for p in metric.sum.data_points]
                elif kind == "histogram":
                    points = [("histogram", p) for p in metric.histogram.data_points]
                elif kind == "summary":
                    points = [("summary", p) for p in metric.summary.data_points]

                for data_type, p in points:
                    value_double = None
                    value_int = None
                    if data_type in ("gauge", "sum"):
                        if p.WhichOneof("value") == "as_double":
                            value_double = p.as_double
                        else:
                            value_int = p.as_int
                    elif data_type in ("histogram", "summary"):
                        value_double = p.sum
                        value_int = p.count

                    yield {
                        "metric_name": metric.name,
                        "description": metric.description,
                        "unit": metric.unit,
                        "data_type": data_type,
                        "start_time_unix_nano": p.start_time_unix_nano,
                        "time_unix_nano": p.time_unix_nano,
                        "value_double": value_double,
                        "value_int": value_int,
                        "scope_name": sm.scope.name,
                        "resource_attributes": resource,
                        "data_point_attributes": _attrs(p.attributes),
                    }
