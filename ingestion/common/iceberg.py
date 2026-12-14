"""Catalog access and Bronze table management, shared by every ingestion service."""
from __future__ import annotations

import os

from pyiceberg.catalog import load_catalog
from pyiceberg.catalog.rest import RestCatalog
from pyiceberg.partitioning import PartitionField, PartitionSpec
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.transforms import DayTransform

BRONZE_NAMESPACE = os.environ.get("BRONZE_NAMESPACE", "bronze")


def catalog() -> RestCatalog:
    """The SeaweedFS Iceberg REST Catalog.

    `credential` drives the OAuth2 client_credentials grant against
    {uri}/v1/oauth/tokens, where SeaweedFS takes the S3 access key as client_id
    and the secret key as client_secret. Trino uses SigV4 against the same
    catalog; both schemes are supported and neither is basic auth.
    """
    access_key = os.environ["S3_ACCESS_KEY"]
    secret_key = os.environ["S3_SECRET_KEY"]
    return load_catalog(
        "rcd",
        **{
            "type": "rest",
            "uri": os.environ["ICEBERG_REST_URI"],
            "warehouse": os.environ.get("ICEBERG_TABLE_BUCKET", "warehouse"),
            "credential": f"{access_key}:{secret_key}",
            "s3.endpoint": os.environ["S3_ENDPOINT"],
            "s3.access-key-id": access_key,
            "s3.secret-access-key": secret_key,
            "s3.region": os.environ.get("S3_REGION", "us-east-1"),
            # SeaweedFS is not a virtual-hosted-style gateway.
            "s3.force-virtual-addressing": "false",
        },
    )


def ensure_table(cat: RestCatalog, name: str, schema: Schema) -> Table:
    """Create the Bronze table if it is absent, partitioned by ingest day.

    Bronze is append-only and partitioned by `days(_ingested_at)`: the ingest
    timestamp always advances, while business and event timestamps sit in fixed
    historical windows and would partition into a handful of huge buckets.
    """
    cat.create_namespace_if_not_exists(BRONZE_NAMESPACE)
    identifier = f"{BRONZE_NAMESPACE}.{name}"
    try:
        return cat.load_table(identifier)
    except Exception:
        field = schema.find_field("_ingested_at")
        spec = PartitionSpec(
            PartitionField(
                source_id=field.field_id,
                field_id=1000,
                transform=DayTransform(),
                name="_ingested_day",
            )
        )
        return cat.create_table(
            identifier=identifier,
            schema=schema,
            partition_spec=spec,
            properties={"format-version": "2"},
        )
