#!/usr/bin/env python3
"""Phase 2 gate: prove the SeaweedFS Iceberg REST Catalog commits a table.

Runs inside a container on rcd-backbone (the catalog is not published to the
host). Stdlib only, so it needs no image build:

    make verify-catalog

Exits non-zero on the first failure, so it works as a CI gate.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

S3_HOST = os.environ.get("SEAWEED_HOST", "seaweedfs")
CATALOG = f"http://{S3_HOST}:8181"
FILER = f"http://{S3_HOST}:8888"
WAREHOUSE = os.environ.get("ICEBERG_TABLE_BUCKET", "warehouse")
AK = os.environ["S3_ACCESS_KEY"]
SK = os.environ["S3_SECRET_KEY"]
NS = "gate_check"
TABLE = "probe"

ok, failed = [], []


def check(label):
    def wrap(fn):
        try:
            detail = fn()
            ok.append((label, detail))
            print(f"ok    {label}" + (f" - {detail}" if detail else ""))
        except Exception as exc:  # noqa: BLE001 - the gate reports, never raises
            failed.append((label, exc))
            print(f"FAIL  {label} - {type(exc).__name__}: {exc}")
        return fn

    return wrap


def req(method, url, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, method=method, data=data)
    if token:
        r.add_header("Authorization", f"Bearer {token}")
    if data:
        r.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def get_token():
    form = urllib.parse.urlencode(
        {"grant_type": "client_credentials", "client_id": AK, "client_secret": SK}
    ).encode()
    r = urllib.request.Request(f"{CATALOG}/v1/oauth/tokens", data=form, method="POST")
    r.add_header("Content-Type", "application/x-www-form-urlencoded")
    with urllib.request.urlopen(r, timeout=30) as resp:
        return json.load(resp)["access_token"]


def main():
    base = f"{CATALOG}/v1/{WAREHOUSE}"

    @check("catalog answers /v1/config")
    def _():
        cfg = req("GET", f"{CATALOG}/v1/config?warehouse=s3://{WAREHOUSE}/")
        return cfg.get("overrides", {}).get("prefix", "")

    token = get_token()
    print(f"ok    OAuth2 client_credentials token ({len(token)} chars)")

    # A rerun must start clean; a leftover table from a failed run is not a failure.
    try:
        req("DELETE", f"{base}/namespaces/{NS}/tables/{TABLE}", token)
    except urllib.error.HTTPError:
        pass
    try:
        req("DELETE", f"{base}/namespaces/{NS}", token)
    except urllib.error.HTTPError:
        pass

    @check("create namespace")
    def _():
        req("POST", f"{base}/namespaces", token, {"namespace": [NS], "properties": {}})
        names = req("GET", f"{base}/namespaces", token)["namespaces"]
        assert [NS] in names, names
        return NS

    @check("create table (commits metadata)")
    def _():
        out = req(
            "POST",
            f"{base}/namespaces/{NS}/tables",
            token,
            {
                "name": TABLE,
                "schema": {
                    "type": "struct",
                    "schema-id": 0,
                    "fields": [
                        {"id": 1, "name": "id", "required": True, "type": "long"},
                        {"id": 2, "name": "payload", "required": False, "type": "string"},
                        {"id": 3, "name": "_ingested_at", "required": False, "type": "timestamptz"},
                    ],
                },
                "partition-spec": {"spec-id": 0, "fields": []},
                "properties": {"format-version": "2"},
            },
        )
        return out["metadata-location"].rsplit("/", 1)[-1]

    @check("load table and read its schema back")
    def _():
        md = req("GET", f"{base}/namespaces/{NS}/tables/{TABLE}", token)["metadata"]
        cols = [f["name"] for f in md["schemas"][0]["fields"]]
        assert cols == ["id", "payload", "_ingested_at"], cols
        return f"format-version {md['format-version']}, {len(cols)} columns"

    @check("schema evolution (add column)")
    def _():
        md = req("GET", f"{base}/namespaces/{NS}/tables/{TABLE}", token)["metadata"]
        req(
            "POST",
            f"{base}/namespaces/{NS}/tables/{TABLE}",
            token,
            {
                "requirements": [{"type": "assert-table-uuid", "uuid": md["table-uuid"]}],
                "updates": [
                    {
                        "action": "add-schema",
                        "schema": {
                            "type": "struct",
                            "schema-id": 1,
                            "fields": md["schemas"][0]["fields"]
                            + [{"id": 4, "name": "_batch_id", "required": False, "type": "string"}],
                        },
                    },
                    {"action": "set-current-schema", "schema-id": -1},
                ],
            },
        )
        after = req("GET", f"{base}/namespaces/{NS}/tables/{TABLE}", token)["metadata"]
        cur = after["current-schema-id"]
        cols = [f["name"] for s in after["schemas"] if s["schema-id"] == cur for f in s["fields"]]
        assert "_batch_id" in cols, cols
        return f"current-schema-id {cur}"

    @check("metadata file is readable and well-formed on storage")
    def _():
        loc = req("GET", f"{base}/namespaces/{NS}/tables/{TABLE}", token)["metadata-location"]
        assert loc.startswith("s3://"), loc
        path = loc[len("s3://"):]
        # Read through the filer rather than S3 so the check needs no SigV4.
        with urllib.request.urlopen(f"{FILER}/buckets/{path}", timeout=30) as resp:
            head = resp.read(1)
            body = head + resp.read()
        # SeaweedFS 3.80 stored aws-chunked uploads with their HTTP chunk framing
        # intact, so files began with a hex length ("706\r\n") instead of their
        # real first byte. A JSON metadata file must start with '{'.
        assert head == b"{", f"starts with {head!r}, not b'{{' - chunk framing?"
        json.loads(body)
        return f"{len(body)} bytes, valid JSON"

    print()
    if failed:
        print(f"GATE FAILED: {len(ok)} passed, {len(failed)} failed")
        return 1
    print(f"GATE PASSED: {len(ok)}/{len(ok)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
