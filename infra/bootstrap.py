#!/usr/bin/env python3
"""Idempotent bootstrap: S3 bucket, Lakekeeper server, Iceberg warehouse.

Re-running this is a no-op that exits 0 (OSS-003). Must run INSIDE the docker
network: Lakekeeper advertises its in-network BASE_URI in /v1/config, so a
host-run client follows http://lakekeeper:8181 and dies on name resolution.

Three things that are easy to get wrong, all learned the hard way:

* ``sts-enabled`` must be **false**. SeaweedFS has no STS/AssumeRole, and
  leaving it true makes warehouse creation fail when Lakekeeper probes for it.
  Credential vending is therefore impossible -- every engine carries static keys.
* The warehouse ``endpoint`` must be the **in-network** address
  (``http://seaweedfs:8333``), never localhost.
* Server bootstrap is a one-time ``POST /management/v1/bootstrap``; treat
  400/409 as already-done rather than an error.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

LAKEKEEPER = os.environ.get("LAKEKEEPER_URI", "http://lakekeeper:8181")
S3_ENDPOINT = os.environ.get("S3_ENDPOINT", "http://seaweedfs:8333")
BUCKET = os.environ.get("S3_BUCKET", "lakehouse")
REGION = os.environ.get("S3_REGION", "local-01")
ACCESS_KEY = os.environ.get("S3_ACCESS_KEY", "lakehouse")
SECRET_KEY = os.environ.get("S3_SECRET_KEY", "lakehouse-secret")
WAREHOUSE = os.environ.get("WAREHOUSE_NAME", "lakehouse")


def step(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def ok(msg: str) -> None:
    print(f"    ok: {msg}", flush=True)


def request(
    method: str, url: str, body: dict | None = None, *, headers: dict | None = None
) -> tuple[int, str]:
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"Content-Type": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()
    except urllib.error.URLError as e:
        print(f"    !! cannot reach {url}: {e.reason}", file=sys.stderr)
        if "lakekeeper" in url or "seaweedfs" in url:
            print(
                "       This script must run INSIDE the docker network "
                "(make bootstrap), not from the host.",
                file=sys.stderr,
            )
        raise SystemExit(1)


# ----------------------------------------------------------------- S3 bucket
def ensure_bucket() -> None:
    step(f"S3 bucket '{BUCKET}' at {S3_ENDPOINT}")
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    s3 = boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=ACCESS_KEY,
        aws_secret_access_key=SECRET_KEY,
        region_name=REGION,
        # SeaweedFS is a path-style gateway, not virtual-hosted-style.
        config=Config(s3={"addressing_style": "path"}, signature_version="s3v4"),
    )
    try:
        s3.head_bucket(Bucket=BUCKET)
        ok("already exists")
        return
    except ClientError:
        pass
    s3.create_bucket(Bucket=BUCKET)
    ok("created")


# --------------------------------------------------------- Lakekeeper server
def ensure_server_bootstrapped() -> None:
    step("Lakekeeper server bootstrap")
    status, body = request("GET", f"{LAKEKEEPER}/management/v1/info")
    if status != 200:
        raise SystemExit(f"    !! /management/v1/info returned {status}: {body}")

    info = json.loads(body)
    if info.get("bootstrapped") is True:
        ok("already bootstrapped")
        return

    status, body = request(
        "POST",
        f"{LAKEKEEPER}/management/v1/bootstrap",
        {"accept-terms-of-use": True},
    )
    if status in (200, 201, 204):
        ok("bootstrapped")
    elif status in (400, 409):
        # The documented already-done signal, not a failure.
        ok(f"already bootstrapped (HTTP {status})")
    else:
        raise SystemExit(f"    !! bootstrap returned {status}: {body}")


# -------------------------------------------------------------- the warehouse
def ensure_warehouse() -> None:
    step(f"warehouse '{WAREHOUSE}'")
    status, body = request("GET", f"{LAKEKEEPER}/management/v1/warehouse")
    if status == 200:
        existing = {w["name"]: w for w in json.loads(body).get("warehouses", [])}
        if WAREHOUSE in existing:
            # Idempotent, but deliberately NOT self-healing: an existing
            # warehouse keeps the storage profile it was created with. If the
            # profile below changes, this script will not retrofit it -- drop
            # the warehouse and re-run, or the change silently has no effect.
            ok(
                f"already exists (id {existing[WAREHOUSE].get('id', '?')}); "
                "storage profile NOT updated -- drop it to change the profile"
            )
            return

    payload = {
        "warehouse-name": WAREHOUSE,
        "storage-profile": {
            "type": "s3",
            "bucket": BUCKET,
            "key-prefix": "warehouse",
            "region": REGION,
            # The settings SeaweedFS requires.
            "flavor": "s3-compat",
            "path-style-access": True,
            "sts-enabled": False,
            # Measured 2026-12-06: with remote signing ON (the default),
            # Lakekeeper advertises s3.remote-signing-enabled=true and forces
            # `py-io-impl: pyiceberg.io.fsspec.FsspecFileIO` in every
            # load-table response, because only fsspec implements its
            # S3V4RestSigner. That drags in s3fs and breaks PyIceberg's
            # append. It also appears to be why DuckDB's direct write got a
            # 403 on the S3 PUT.
            #
            # Remote signing buys nothing here: SeaweedFS has no STS, so
            # sts-enabled is already false and every engine carries static
            # keys regardless. Turning it off lets each client sign for
            # itself with those keys.
            "remote-signing-enabled": False,
            "endpoint": S3_ENDPOINT,
        },
        "storage-credential": {
            "type": "s3",
            "credential-type": "access-key",
            "aws-access-key-id": ACCESS_KEY,
            "aws-secret-access-key": SECRET_KEY,
        },
    }
    status, body = request("POST", f"{LAKEKEEPER}/management/v1/warehouse", payload)
    if status in (200, 201):
        ok(f"created (id {json.loads(body).get('warehouse-id', '?')})")
    elif status == 409:
        ok("already exists (HTTP 409)")
    else:
        raise SystemExit(
            f"    !! warehouse creation returned {status}: {body}\n"
            "       If this mentions STS, confirm sts-enabled is false."
        )


if __name__ == "__main__":
    ensure_bucket()
    ensure_server_bootstrapped()
    ensure_warehouse()
    print("\nbootstrap complete.", flush=True)
