#!/usr/bin/env python3
"""Register Trino as a Superset database, idempotently.

Superset connects to Trino, never to object storage directly (PLAN.md 9.2).
Runs inside the Superset container, which already has its API and drivers:

    make superset-trino

Re-running updates the existing entry rather than creating a duplicate.
"""
import json
import os
import urllib.error
import urllib.request

BASE = "http://localhost:8088"
NAME = "Trino (Iceberg)"
URI = f"trino://superset@{os.environ.get('TRINO_HOST', 'trino')}:{os.environ.get('TRINO_PORT', '8080')}/{os.environ.get('TRINO_CATALOG', 'iceberg')}"


def call(method, path, token=None, body=None, csrf=None, cookie=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(f"{BASE}{path}", method=method, data=data)
    r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", f"Bearer {token}")
    if csrf:
        r.add_header("X-CSRFToken", csrf)
    if cookie:
        r.add_header("Cookie", cookie)
    with urllib.request.urlopen(r, timeout=60) as resp:
        return json.loads(resp.read() or b"{}"), resp.headers.get("Set-Cookie", "")


def main():
    token, _ = call(
        "POST",
        "/api/v1/security/login",
        body={
            "username": os.environ["SUPERSET_ADMIN_USER"],
            "password": os.environ["SUPERSET_ADMIN_PASSWORD"],
            "provider": "db",
            "refresh": True,
        },
    )
    access = token["access_token"]

    csrf_body, cookie = call("GET", "/api/v1/security/csrf_token/", token=access)
    csrf = csrf_body["result"]

    existing, _ = call("GET", "/api/v1/database/", token=access)
    match = next((d for d in existing.get("result", []) if d["database_name"] == NAME), None)

    payload = {
        "database_name": NAME,
        "sqlalchemy_uri": URI,
        "expose_in_sqllab": True,
        "allow_ctas": False,
        "allow_cvas": False,
        "allow_dml": False,
    }

    if match:
        call("PUT", f"/api/v1/database/{match['id']}", token=access, body=payload,
             csrf=csrf, cookie=cookie)
        print(f"updated database {match['id']}: {NAME} -> {URI}")
    else:
        out, _ = call("POST", "/api/v1/database/", token=access, body=payload,
                      csrf=csrf, cookie=cookie)
        print(f"created database {out.get('id')}: {NAME} -> {URI}")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as exc:
        print(f"FAILED {exc.code}: {exc.read().decode()[:300]}")
        raise SystemExit(1)
