# Airflow DAGs

One DAG per ingestion family plus the transformation and maintenance DAGs
(PLAN.md 7.2). Mounted into the Airflow containers by `docker/processing`.

| DAG | Trigger | Does |
|---|---|---|
| `cdc_postgres_bronze` | 15 min | process Debezium topics into Bronze |
| `cdc_sqlserver_bronze` | 15 min | same, pending connector validation |
| `mongo_incremental_bronze` | 15 min | watermark extraction, 13 collections |
| `files_parquet_bronze` | 15 min | manifest scan of `data/landing/parquet` |
| `files_csv_bronze` | 15 min | manifest scan of `data/landing/csv` |
| `files_xlsx_bronze` | 15 min | workbook inspection and schema validation |
| `dbt_silver` | after Bronze | `dbt build` on Silver models |
| `dbt_gold` | after Silver tests pass | `dbt build` on Gold models |
| `metadata_ingest` | daily | OpenMetadata ingestion and lineage |
| `iceberg_maintenance` | daily | compaction, snapshot expiry, orphan cleanup |

Telemetry ingestion runs as a continuous service, not a DAG (PLAN.md 5.5).
