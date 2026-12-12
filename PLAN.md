# Product Requirements Document (PRD)
# RCD Commerce Lakehouse

**Document status:** Initial Draft  
**Version:** 1.0  
**Date:** December 12, 2026  
**Project:** RCD Commerce Lakehouse  
**Deployment target:** Development environment  
**Infrastructure:** Proxmox + Linux VM + Docker Compose  
**Architecture:** Open-source Lakehouse using Apache Iceberg

---

# 1. Executive Summary

The RCD Commerce Lakehouse project aims to build a centralized analytical data platform that consolidates data from multiple operational and analytical sources into a unified, open-source Lakehouse architecture.

The platform will ingest structured, semi-structured, file-based, and operational telemetry data from the RCD Commerce ecosystem.

The architecture will use a Medallion approach:

- **Bronze:** Raw data ingestion and historical source preservation.
- **Silver:** Standardized, validated, deduplicated, and conformed datasets.
- **Gold:** Business-ready datasets, analytical models, facts, dimensions, and aggregations.

Apache Iceberg will provide the table format, SeaweedFS will provide object storage and the Iceberg REST Catalog, Trino will provide distributed SQL query capabilities, and Apache Superset will provide business intelligence and visualization.

The initial implementation will prioritize a development environment hosted on a single Proxmox server. All Lakehouse components will run inside one Linux VM using Docker Engine and Docker Compose.

Kubernetes is explicitly out of scope for the initial implementation.

The project will initially onboard a representative subset of the available datasets across all source types. Once the architecture is validated, the remaining datasets will be progressively integrated.

# 2. Business Objectives

## 2.1 Primary Objectives

1. Centralize analytical data from the RCD Commerce ecosystem.
2. Build a unified analytical storage layer using Apache Iceberg.
3. Support incremental ingestion and historical data preservation.
4. Enable analytical SQL queries through Trino.
5. Provide business dashboards and self-service analytics through Superset.
6. Support real-time ingestion of logs, metrics, and traces.
7. Implement data quality validation and transformation workflows.
8. Provide centralized metadata discovery, lineage, and governance.
9. Keep the platform based on open-source technologies.
10. Establish an architecture that can evolve beyond the initial development environment.

## 2.2 Non-Goals

The following are not part of the initial implementation:

- Kubernetes or RKE2 deployment.
- Multi-node high availability.
- Ceph or distributed storage infrastructure.
- Production-grade disaster recovery.
- ClickHouse-based analytical serving.
- Enterprise SSO and centralized identity management.
- Advanced dataset-level access policies.
- Full migration of operational databases into the Lakehouse.
- Immediate onboarding of all 55 datasets.

# 3. Source Systems and Data Inventory

The Lakehouse will integrate seven source categories.

## 3.1 Source Inventory

| Source | Datasets | Description |
|---|---:|---|
| PostgreSQL | 16 | RCD Commerce Platform — OLTP |
| SQL Server | 9 | RCD ERP — finance, manufacturing, HCM |
| MongoDB | 13 | Content, conversations, engagement |
| Parquet | 6 | High-volume append-only event datasets |
| CSV | 3 | Vendor and SaaS data exports |
| XLSX | 2 | Finance and agency workbooks |
| OpenTelemetry | 6 | Logs, traces, and metrics |
| **Total** | **55** | |

The inventory contains 52 datasets available in every profile, plus three additional load-test datasets.

## 3.2 PostgreSQL — RCD Commerce Platform

**Database:** `rcd_corp`  
**Container reference:** `rcd_postgres`  
**Image:** `postgres:16-alpine`  
**Port:** `5432`  
**Tables:** 16

| Table |
|---|
| customers |
| products |
| employees |
| suppliers |
| stores |
| warehouses |
| orders |
| order_items |
| payments |
| invoices |
| campaigns |
| leads |
| tickets |
| shipments |
| purchase_orders |
| returns |

The source database is the operational system of record.

The table names must remain aligned with the existing `__tablename__` definitions in `api/models.py`. The Lakehouse must not require changes to the existing REST or GraphQL API.

**Ingestion strategy:** Debezium CDC.

## 3.3 SQL Server — RCD ERP

**Container reference:** `rcd_sqlserver`  
**Image:** `mssql/server:2025-latest`  
**Port:** `1433`  
**Tables:** 9

| Table |
|---|
| transactions |
| expenses |
| rcd_card_transactions |
| stock_movements |
| production_runs |
| quality_checks |
| maintenance_events |
| attendance |
| performance_reviews |

The SQL Server source represents legacy ERP and operational systems, including finance, manufacturing, and human resources.

**Ingestion strategy:** Debezium CDC, subject to connector compatibility validation.

## 3.4 MongoDB — Content and Engagement

**Container reference:** `rcd_mongodb`  
**Image:** `mongo:7`  
**Port:** `27017`  
**Collections:** 13

| Collection |
|---|
| social_accounts |
| social_posts |
| social_metrics |
| social_comments |
| social_mentions |
| social_dms |
| influencer_partnerships |
| influencer_posts |
| community_forum_posts |
| reviews |
| ticket_messages |
| call_center_calls |
| engagement_surveys |

**Ingestion strategy:** Incremental watermark-based extraction.

The implementation must support reliable modification timestamps and a strategy for detecting deleted documents.

## 3.5 Parquet Datasets

| Dataset |
|---|
| web_sessions |
| shopping_cart_events |
| campaign_events |
| email_events |
| ab_test_exposures |
| inventory_snapshots |

**Location:** `output/parquet/<table>/data.parquet`

These datasets are currently flat-file datasets and are not date-partitioned.

The ingestion process must detect new and changed files using file manifests, checksums, or equivalent mechanisms.

## 3.6 CSV Datasets

| Dataset | Source |
|---|---|
| fx_rates | Rate-provider feed |
| training_records | LMS export |
| recruitment_pipeline | ATS export |

**Location:** `output/csv/<table>.csv`

## 3.7 XLSX Datasets

| Dataset | Source |
|---|---|
| budgets | Finance planning |
| social_ad_spend | Advertising agency |

**Location:** `output/xlsx/<table>.xlsx`

The ingestion process must support workbook and worksheet inspection, column normalization, and schema validation.

## 3.8 OpenTelemetry Datasets

Six operational datasets will be captured.

| Signal | Dataset | Operational destination |
|---|---|---|
| Logs | errors | Loki |
| Logs | security_events | Loki |
| Logs | app_logs | Loki |
| Traces | deployments | Tempo |
| Traces | api_requests | Tempo |
| Metrics | machine_telemetry | Prometheus |

Three datasets are available only in the load-test profile:

- `machine_telemetry`
- `app_logs`
- `api_requests`

The architecture must support continuous telemetry ingestion independently of the standard batch schedule.

# 4. Logical Architecture

## 4.1 Architecture Overview

The platform will follow a Medallion architecture combined with domain-oriented data organization.

**Bronze Layer**

- Raw source data.
- Historical CDC records.
- Original source identifiers.
- Ingestion metadata.
- Source transaction metadata.
- Raw telemetry events.
- File ingestion metadata.

**Silver Layer**

- Standardized schemas.
- Deduplicated records.
- Validated datasets.
- Conformed entities.
- Current-state representations.
- Selective Slowly Changing Dimension Type 2 history.

**Gold Layer**

- Business dimensions and facts.
- Analytical marts.
- Aggregated datasets.
- Business KPIs.
- Reporting-ready data.

## 4.2 Business Domains

The initial logical domains are:

1. Sales & Commerce
2. Finance
3. Marketing
4. Customer & Engagement
5. Inventory & Supply Chain
6. HR & People
7. Manufacturing
8. Digital & Telemetry

Each domain should organize its relevant Bronze, Silver, and Gold datasets.

## 4.3 Historical Data Management

Bronze must preserve the complete CDC history received from supported sources.

For CDC records, preserve:

- Source table and primary key.
- Original source payload.
- Operation type (`c`, `u`, `d`).
- Source transaction metadata.
- Source change timestamp.
- Ingestion timestamp.
- Connector metadata, including LSN and transaction identifiers where available.

Silver will provide current-state tables and selectively maintain SCD Type 2 history.

Where SCD Type 2 is required, use fields such as:

- `valid_from`
- `valid_to`
- `is_current`

The implementation must address duplicate events, late-arriving events, event ordering, retries, and source deletes.

# 5. Ingestion Architecture

## 5.1 Ingestion Frequency

Conventional sources will use a 15-minute micro-batch processing cadence.

| Source | Ingestion method | Processing cadence |
|---|---|---|
| PostgreSQL | CDC | Continuous capture; 15-minute processing windows |
| SQL Server | CDC | Continuous capture; 15-minute processing windows |
| MongoDB | Watermark extraction | Every 15 minutes |
| Parquet | File detection | Every 15 minutes |
| CSV | File detection | Every 15 minutes |
| XLSX | File detection | Every 15 minutes |
| OpenTelemetry | Streaming | Continuous |

The 15-minute cadence is a scheduling decision, not a guaranteed end-to-end data freshness SLA. Explicit freshness targets must be established separately.

## 5.2 CDC Architecture

Apache Kafka, Kafka Connect, and Debezium will provide the CDC infrastructure.

Logical flow:

1. Debezium connects to the source databases.
2. Kafka Connect captures database changes.
3. CDC events are published to Kafka topics.
4. Kafka buffers and retains events for replay.
5. A CDC ingestion service consumes the topics.
6. Events are written into Apache Iceberg Bronze tables.
7. Airflow coordinates downstream processing.

Airflow is the orchestration layer. It is not responsible for reading database transaction logs.

The implementation must preserve CDC operation types and source metadata.

Kafka offsets must not be committed before the corresponding data has been durably committed to Iceberg. Retry and idempotency behavior must be explicitly implemented.

## 5.3 MongoDB Ingestion

MongoDB will use watermark-based incremental extraction.

Requirements:

- Identify records modified since the previous successful extraction.
- Maintain extraction checkpoints.
- Support retries without duplicating records.
- Detect deleted documents.
- Preserve source identifiers and ingestion metadata.

The availability and reliability of source modification timestamps must be validated.

## 5.4 File-Based Ingestion

File ingestion must support:

- File discovery.
- File manifests.
- Checksums or equivalent change detection.
- Schema validation.
- Duplicate file detection.
- Failed-file quarantine.
- Ingestion status tracking.
- Retry mechanisms.

File ingestion must not assume that every file represents a new dataset or a complete replacement.

## 5.5 Telemetry Ingestion

The telemetry pipeline will use the OpenTelemetry Collector and Kafka.

Logical flow:

1. Applications and infrastructure emit telemetry.
2. OpenTelemetry Collector receives logs, traces, and metrics.
3. Collector exports telemetry to Kafka.
4. Separate topics are maintained for logs, metrics, and traces.
5. Telemetry ingestion services consume Kafka events.
6. Events are written to Iceberg Bronze.
7. The Collector also routes operational telemetry to the existing observability backends.

The original OTel resource attributes, event attributes, timestamps, and metadata must be preserved.

# 6. Storage and Table Format

## 6.1 Object Storage

**Technology:** SeaweedFS

SeaweedFS will provide the object storage layer for the Lakehouse.

Requirements:

- Persistent object storage.
- S3-compatible access for supported clients.
- Storage for Iceberg data files.
- Storage for Iceberg metadata and snapshots.
- Configurable bucket and namespace organization.
- Persistent Docker volumes or bind mounts.
- Backup and recovery procedures.

## 6.2 Table Format

**Technology:** Apache Iceberg

Apache Iceberg will be the standard table format across the Lakehouse.

Requirements:

- ACID table operations.
- Schema evolution.
- Snapshot-based historical access.
- Partition evolution.
- Metadata management.
- Concurrent read support.
- Controlled write concurrency.
- Snapshot expiration and orphan-file cleanup.

## 6.3 Iceberg Catalog

**Technology:** SeaweedFS built-in Iceberg REST Catalog

The initial architecture will use the Iceberg REST Catalog provided by SeaweedFS.

The catalog must be validated for:

- Namespace operations.
- Table creation and commits.
- Schema evolution.
- Snapshot management.
- Concurrent commit behavior.
- Authentication and authorization.
- S3 endpoint and credential compatibility.
- Interoperability with Trino and DuckDB.

The Iceberg catalog is distinct from the enterprise metadata catalog.

# 7. Transformation and Orchestration

## 7.1 Transformation Engine

**Technologies:**
- dbt
- DuckDB
- Python

dbt will define and manage Silver and Gold transformations.

DuckDB will serve as the embedded SQL execution engine for dbt transformations.

Python will support ingestion services, specialized processing, and integration tasks.

## 7.2 Orchestration

**Technology:** Apache Airflow

Airflow will coordinate:

- Scheduled extraction workflows.
- File ingestion workflows.
- CDC downstream processing.
- Bronze-to-Silver transformations.
- Silver-to-Gold transformations.
- Data quality tests.
- Metadata ingestion.
- Maintenance tasks.
- Dependency management and retries.

## 7.3 Transformation Requirements

The platform must support:

- Incremental transformations.
- Full-refresh transformations where appropriate.
- Dependency-aware execution.
- Schema evolution handling.
- Retry mechanisms.
- Execution logging.
- Data lineage integration.

**Important integration validation:** dbt-duckdb must be tested against the SeaweedFS Iceberg REST Catalog. Table creation, incremental writes, schema evolution, and concurrent commit behavior are required integration tests.

# 8. Data Quality

**Technology:** dbt native tests.

Great Expectations and Soda Core are not required for Phase 1.

## 8.1 Required Tests

- `not_null`
- `unique`
- `relationships`
- `accepted_values`
- Custom SQL tests

## 8.2 Quality by Layer

**Bronze**

- Source schema validation.
- Required ingestion metadata.
- Valid source identifiers.
- Basic structural checks.

**Silver**

- Data type validation.
- Uniqueness.
- Referential integrity.
- Standardized values.
- Deduplication checks.
- Business entity consistency.

**Gold**

- Business calculation validation.
- Aggregation consistency.
- KPI validation.
- Fact and dimension relationships.

Critical data quality failures must prevent dependent Gold datasets from being published.

# 9. Query and Visualization Architecture

## 9.1 Query Engine

**Technology:** Trino

Trino will provide the SQL query interface for the Iceberg Lakehouse.

Logical flow:

`Apache Iceberg → SeaweedFS → Trino → Apache Superset`

Trino must be configured to access the SeaweedFS object storage endpoint and Iceberg REST Catalog.

## 9.2 Business Intelligence

**Technology:** Apache Superset

Superset will be the business intelligence and visualization layer.

Requirements:

- SQL-based dataset exploration.
- Dashboard creation.
- Business KPI visualization.
- Analytical reports.
- Shared dashboards.
- Trino connectivity.
- User authentication.

Superset will connect to Trino rather than querying raw object storage directly.

## 9.3 Operational Observability

Grafana will remain separate from business BI.

| Technology | Responsibility |
|---|---|
| Grafana | Operational dashboards |
| Prometheus | Metrics |
| Loki | Logs |
| Tempo | Traces |
| OpenTelemetry Collector | Telemetry collection and routing |

ClickHouse is explicitly deferred from Phase 1. It may be evaluated later if workload requirements justify a dedicated low-latency analytical serving engine.

# 10. Metadata and Governance

**Technology:** OpenMetadata

OpenMetadata will provide the centralized metadata and governance interface.

## 10.1 Required Capabilities

- Technical metadata discovery.
- Dataset cataloging.
- Dataset ownership.
- Metadata search.
- Data lineage.
- Pipeline lineage.
- Query lineage.
- BI lineage.
- Metadata ingestion.
- Data classification.
- Data quality visibility.

## 10.2 Integrations

The implementation should integrate OpenMetadata with:

- Airflow.
- dbt.
- Trino.
- Superset.
- Kafka.
- Iceberg and SeaweedFS, where supported.

Custom metadata ingestion may be required for integrations not natively supported by the selected versions.

OpenMetadata is not a replacement for the Iceberg REST Catalog.

# 11. Infrastructure and Deployment Architecture

## 11.1 Hosting Platform

**Hypervisor:** Proxmox

The initial development environment will run on a single physical Proxmox host.

A single Linux VM will host all Lakehouse services.

No multi-node cluster is required.

## 11.2 Operating Model

**Container platform:** Docker Engine  
**Orchestration:** Docker Compose

All Lakehouse components will run inside Docker containers.

Kubernetes, RKE2, and other Kubernetes distributions are explicitly excluded from the initial implementation.

## 11.3 VM Architecture

One Linux VM will host:

- Docker Engine.
- Docker Compose.
- All Lakehouse service containers.
- Reverse proxy.
- Persistent storage mounts.
- Configuration files.
- Operational scripts.

Exact CPU, RAM, and disk sizing remains open and must be determined after service deployment and workload validation.

## 11.4 Docker Compose Organization

Multiple Compose files will be used to organize the services by responsibility.

Proposed repository structure:

```text
rcd-commerce-lakehouse/
│
├── docker/
│   ├── infrastructure/
│   │   └── docker-compose.yml
│   │
│   ├── ingestion/
│   │   └── docker-compose.yml
│   │
│   ├── processing/
│   │   └── docker-compose.yml
│   │
│   ├── analytics/
│   │   └── docker-compose.yml
│   │
│   └── governance/
│       └── docker-compose.yml
│
├── config/
│   ├── kafka/
│   ├── trino/
│   ├── airflow/
│   ├── dbt/
│   └── superset/
│
├── dags/
├── dbt/
├── ingestion/
├── scripts/
├── data/
├── secrets/
│
├── .env.example
├── .gitignore
└── README.md
```

The Compose files will share external Docker networks and persistent volumes where necessary.

The exact allocation of supporting databases and dependencies must be documented to avoid duplicate infrastructure services.

## 11.5 Reverse Proxy

**Technology:** Traefik

Traefik will provide centralized routing to the web interfaces.

Requirements:

- Centralized routing.
- Docker service discovery.
- Hostname-based routing.
- TLS support.
- Access control integration where needed.
- No unnecessary exposure of internal service endpoints.

Only required web applications should be exposed through the reverse proxy.

Kafka, database, and internal service ports should remain on private Docker networks unless an explicit operational requirement exists.

## 11.6 Hostname Resolution

The development environment will use local hosts-file entries.

Each hostname will resolve to the Linux VM IP address.

Example naming convention:

```text
airflow.rcd.test
superset.rcd.test
trino.rcd.test
metadata.rcd.test
storage.rcd.test
kafka.rcd.test
```

The `.test` domain is proposed for development use to avoid potential conflicts associated with `.local`.

The actual VM IP address and final hostname list remain to be configured.

## 11.7 Docker Networking

The selected network architecture is hybrid.

It will combine a shared internal backbone with dedicated functional networks.

Proposed networks:

- `rcd-backbone`
- `rcd-ingestion`
- `rcd-processing`
- `rcd-analytics`
- `rcd-governance`
- `rcd-proxy`

Services will join only the networks required for their responsibilities.

## 11.8 Source System Connectivity

The operational source systems will remain external to the Lakehouse VM.

The Lakehouse will connect to the sources over direct private LAN connectivity.

Requirements:

- Private IP connectivity.
- Explicit port configuration.
- Restricted network access.
- Source-specific credentials.
- Connectivity health checks.
- No unnecessary exposure of source database services.

The source systems will remain independently deployed and managed.

# 12. Observability Architecture

The platform will use an open-source observability stack.

| Component | Technology | Responsibility |
|---|---|---|
| Collection | OpenTelemetry Collector | Receive and route telemetry |
| Metrics | Prometheus | Metrics storage and querying |
| Dashboards | Grafana | Operational dashboards |
| Logs | Loki | Log storage and querying |
| Traces | Tempo | Distributed tracing |

The Collector will route telemetry to both:

1. Operational observability backends.
2. Kafka for downstream Lakehouse ingestion.

The implementation must monitor:

- Container health.
- Service availability.
- CPU and memory consumption.
- Disk utilization.
- Kafka broker health.
- Kafka consumer lag.
- Debezium connector health.
- Airflow workflow status.
- Ingestion errors.
- Data quality failures.
- Trino query execution.
- Storage capacity.

# 13. Security Requirements

## 13.1 Authentication

Phase 1 will use basic authentication.

Requirements:

- Individual application user accounts.
- Unique service credentials.
- Application-specific authentication.
- No default credentials.
- No unnecessary anonymous access.

Centralized identity, SSO, and advanced RBAC are deferred.

## 13.2 Secrets Management

**Selected approach:** Environment-based `.env` files.

Requirements:

- `.env.example` provides documented placeholders.
- Actual `.env` files must be excluded from Git.
- Credentials must not be hardcoded in Compose files.
- Services should receive only the credentials they require.
- Secrets must not appear in application logs.

Docker Secrets or HashiCorp Vault may be evaluated for a future production deployment.

## 13.3 Network Security

- Internal services must use private Docker networks.
- Only necessary endpoints should be exposed.
- Source database connectivity must be restricted.
- Administrative interfaces must require authentication.
- TLS should be supported through Traefik.
- Unnecessary host port publishing must be avoided.

# 14. Backup and Recovery

The backup strategy will combine VM-level and application-level backups.

## 14.1 Proxmox Backups

- Back up the entire Lakehouse VM.
- Automate backup scheduling.
- Retain multiple recovery points.
- Document VM restoration procedures.

## 14.2 Application-Level Backups

| Component | Backup scope |
|---|---|
| SeaweedFS | Object data and Iceberg table files |
| Kafka | Topic configuration and critical metadata; define retention and replay strategy |
| Airflow | DAGs, configuration, metadata database |
| dbt | Project files and configuration |
| Superset | Metadata database and dashboards |
| OpenMetadata | Metadata database and search/index data |
| Traefik | Configuration and certificates |

Application-level backup procedures must be consistent with the persistence requirements of each service.

Backups should be stored outside the VM's primary storage whenever possible.

A backup stored only on the same physical Proxmox host does not protect against host or disk failure.

The source systems are external and remain under their own backup policies.

# 15. Data Retention

Retention policies will be configurable by domain and dataset.

## 15.1 Requirements

- Configurable retention periods per dataset.
- Different policies for Bronze, Silver, and Gold.
- Policies organized by business domain.
- No automatic deletion during initial development.
- Controlled Iceberg snapshot expiration.
- Controlled orphan-file cleanup.
- Documented deletion and recovery behavior.

Initial retention values remain undefined.

The development environment will preserve data until explicit retention policies are established.

# 16. Implementation Strategy

The initial implementation will use a representative subset of datasets across every source type.

The purpose is to validate the complete architecture before onboarding all 55 datasets.

## Phase 1 — Infrastructure Foundation

- Prepare the Proxmox Linux VM.
- Install Docker Engine and Docker Compose.
- Establish repository structure.
- Configure `.env` files.
- Create Docker networks.
- Deploy Traefik.
- Configure hostname resolution.
- Establish persistent storage.

## Phase 2 — Core Lakehouse Infrastructure

- Deploy SeaweedFS.
- Configure the Iceberg REST Catalog.
- Deploy Kafka.
- Deploy Kafka Connect.
- Configure Debezium.
- Deploy Trino.
- Validate Iceberg interoperability.

## Phase 3 — Data Ingestion

- Implement PostgreSQL CDC.
- Implement SQL Server CDC.
- Implement MongoDB incremental extraction.
- Implement Parquet ingestion.
- Implement CSV ingestion.
- Implement XLSX ingestion.
- Implement OpenTelemetry streaming ingestion.

## Phase 4 — Processing and Orchestration

- Deploy Airflow.
- Configure dbt.
- Integrate DuckDB.
- Implement Bronze-to-Silver transformations.
- Implement Silver-to-Gold transformations.
- Configure data quality tests.

## Phase 5 — Analytics and Governance

- Deploy Superset.
- Connect Superset to Trino.
- Deploy OpenMetadata.
- Configure metadata ingestion.
- Validate lineage.
- Create initial business dashboards.

## Phase 6 — Observability and Operations

- Deploy OpenTelemetry Collector.
- Deploy Prometheus.
- Deploy Grafana.
- Deploy Loki.
- Deploy Tempo.
- Configure health monitoring.
- Configure backup procedures.
- Validate restoration.

## Phase 7 — Dataset Expansion

- Onboard remaining datasets.
- Expand business-domain coverage.
- Add additional transformations.
- Expand dashboards and analytical models.
- Establish retention policies.

# 17. Non-Functional Requirements

## 17.1 Maintainability

- All services must be containerized.
- Compose configurations must be version-controlled.
- Configuration must be separated from application code.
- Deployment instructions must be documented.
- Service dependencies must be explicit.

## 17.2 Reliability

- Persistent services must use durable storage.
- Ingestion processes must support retries.
- CDC processing must support replay.
- Processing must be idempotent.
- Failed ingestion must be observable.
- Backups and restoration must be documented.

## 17.3 Scalability

The architecture should allow future expansion through:

- Additional Docker hosts.
- Dedicated processing resources.
- Additional Kafka brokers.
- Additional Trino workers.
- Expanded SeaweedFS capacity.
- Dedicated analytical serving engines if justified.

These are future evolution paths, not initial deployment requirements.

## 17.4 Performance

Performance targets will be established after baseline workload testing.

The initial architecture must avoid:

- Uncontrolled small-file generation.
- Unbounded Kafka retention.
- Excessive concurrent Iceberg writes.
- Uncontrolled container resource consumption.
- Unnecessary full-table extraction.

# 18. Risks and Technical Validation

The following items require explicit validation during implementation.

| Risk | Required action |
|---|---|
| SQL Server 2025 and Debezium compatibility | Test the selected connector and SQL Server version before committing to the implementation |
| SeaweedFS Iceberg REST Catalog maturity | Validate catalog operations and release-specific compatibility |
| dbt-duckdb and Iceberg integration | Test table creation, incremental writes, schema evolution, and concurrent commits |
| Trino and SeaweedFS interoperability | Validate S3 access and Iceberg REST Catalog configuration |
| OpenMetadata integrations | Confirm supported versions and identify integrations requiring custom ingestion |
| Kafka-to-Iceberg consistency | Ensure durable Iceberg commits before Kafka offsets are committed |
| MongoDB deletions | Define hard-delete detection and reliable watermark handling |
| Telemetry file sizes | Tune batching and commit intervals to avoid small files |
| Docker VM capacity | Measure actual CPU, memory, and disk requirements |
| Single-host deployment | Document the lack of host-level high availability |
| Metadata database dependencies | Identify and persist the databases and search services required by Airflow, Superset, and OpenMetadata |

# 19. Acceptance Criteria

The initial implementation will be considered successful when the following criteria are met.

## Infrastructure

- [ ] Lakehouse VM runs successfully on Proxmox.
- [ ] Docker Engine and Docker Compose are operational.
- [ ] Multiple Compose files can be deployed and managed independently.
- [ ] Traefik routes required web applications.
- [ ] Internal Docker networks are configured.
- [ ] Persistent storage is configured.

## Storage and Catalog

- [ ] SeaweedFS stores Iceberg data files.
- [ ] Iceberg REST Catalog is operational.
- [ ] Trino can discover and query Iceberg tables.
- [ ] Iceberg schema evolution is validated.

## Ingestion

- [ ] PostgreSQL CDC works.
- [ ] SQL Server CDC works.
- [ ] MongoDB incremental extraction works.
- [ ] Parquet ingestion works.
- [ ] CSV ingestion works.
- [ ] XLSX ingestion works.
- [ ] OpenTelemetry streaming ingestion works.
- [ ] Retries and ingestion checkpoints are validated.

## Processing

- [ ] Bronze datasets are created.
- [ ] Silver transformations execute through dbt and DuckDB.
- [ ] Gold transformations execute successfully.
- [ ] Data quality tests run automatically.
- [ ] Critical quality failures block dependent Gold publication.

## Analytics

- [ ] Trino executes analytical queries.
- [ ] Superset connects to Trino.
- [ ] Initial dashboards are published.
- [ ] Grafana displays operational telemetry.

## Governance

- [ ] OpenMetadata discovers selected datasets.
- [ ] Technical metadata is available.
- [ ] Lineage is validated for supported workflows.
- [ ] Dataset ownership and classification can be managed.

## Operations

- [ ] Service health is observable.
- [ ] Backup procedures execute successfully.
- [ ] VM restoration is tested.
- [ ] Application-level restoration is tested.
- [ ] Deployment and operational documentation is available.

# 20. Open Decisions and Follow-Up Work

The following decisions remain open and must be resolved during detailed technical design.

| Area | Open item |
|---|---|
| Infrastructure sizing | Final VM vCPU, RAM, and storage allocation |
| Operating system | Select and pin Linux distribution and version |
| Compose deployment | Finalize service dependencies and deployment order |
| Source connectivity | Confirm source IPs, ports, credentials, and connectivity |
| File ingestion | Define shared storage or file-transfer mechanism |
| CDC | Confirm Debezium compatibility with SQL Server 2025 |
| Kafka | Define broker configuration, topic naming, replication assumptions, and retention |
| Schema management | Decide whether to introduce a Schema Registry |
| CDC reliability | Define dead-letter queues and commit/checkpoint semantics |
| Freshness | Define end-to-end freshness targets for conventional and telemetry datasets |
| Retention | Define actual retention periods per domain and dataset |
| Security | Define initial users, credentials, and application-level permissions |
| TLS | Define development certificate strategy |
| Backup | Define schedules, retention periods, and external backup destination |
| Data volume | Establish initial storage volume and expected growth |
| Workload | Establish expected concurrent users and analytical query patterns |
| Catalog | Pin compatible SeaweedFS, Iceberg, Trino, and DuckDB versions |
| Metadata | Confirm OpenMetadata database and search dependencies |
| Implementation scope | Select the exact representative datasets for the first ingestion milestone |

# 21. Final Architecture Summary

| Layer | Selected technology |
|---|---|
| Hypervisor | Proxmox |
| Compute | Single Linux VM |
| Container runtime | Docker Engine |
| Container orchestration | Docker Compose |
| Reverse proxy | Traefik |
| Object storage | SeaweedFS |
| Table format | Apache Iceberg |
| Iceberg catalog | SeaweedFS Iceberg REST Catalog |
| CDC | Debezium |
| CDC transport | Apache Kafka |
| Connector runtime | Kafka Connect |
| Orchestration | Apache Airflow |
| Transformation | dbt |
| SQL processing | DuckDB |
| Query engine | Trino |
| Business intelligence | Apache Superset |
| Metadata and governance | OpenMetadata |
| Telemetry collection | OpenTelemetry Collector |
| Metrics | Prometheus |
| Dashboards | Grafana |
| Logs | Loki |
| Traces | Tempo |
| Secrets | `.env` files |
| Backup | Proxmox + application-level |
| Retention | Configurable by domain and dataset |

---

**End of PRD — Version 1.0**

This document defines the initial product and architecture requirements for the RCD Commerce Lakehouse development environment. Detailed implementation specifications, exact resource sizing, version pinning, and operational policies will be finalized during technical design and validation.