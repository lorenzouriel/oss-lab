#  oss-lab -- open-source lakehouse over rcd-corp's source landscape.
#
#  Target names are the contract from OSS-010. Keep `make help` accurate:
#  a target nobody can discover is a target nobody runs.
#
#  rcd-corp must be up first (ADR 0002). The `core` slice joins its compose
#  network as external, and anything touching the lake runs in a container on
#  that network -- never from the host, because Lakekeeper advertises its
#  in-network BASE_URI in /v1/config.

SHELL := /bin/bash
.DEFAULT_GOAL := help

COMPOSE_CORE := docker compose --env-file compose/.env -f compose/docker-compose.core.yml
RCD_DIR      ?= $(HOME)/Workspace/Projects/labs/rcd-corp
TRINO_URL    ?= http://localhost:8080

.PHONY: help venv core-up core-down core-reset core-logs ps bootstrap spike \
        rcd-up rcd-down rcd-generate check-rcd test test-dags test-dbt-unit \
        test-dbt smoke config

help: ## Show this help
	@echo "oss-lab targets:"
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'
	@echo
	@echo "Phase 0 from cold: make rcd-up rcd-generate core-up bootstrap spike"

# ------------------------------------------------------------------ local env
venv: ## Create the local Python env (host-side tooling only)
	python3 -m venv .venv
	.venv/bin/python -m pip install --upgrade pip
	@echo "Activate with: source .venv/bin/activate"

# --------------------------------------------------------------- rcd-corp (source)
# Convenience wrappers only. Treat any rcd-corp *change* as out of scope.
rcd-up: ## Start rcd-corp's source stack (must be up before core)
	cd $(RCD_DIR) && docker compose up -d
	@echo "rcd-corp up. NOTE: the streamer is deliberately NOT started --"
	@echo "it appends continuously and makes every row count untrustworthy."

rcd-down: ## Stop rcd-corp's source stack
	cd $(RCD_DIR) && docker compose down

rcd-generate: ## Generate the demo dataset into rcd-corp's stores
	cd $(RCD_DIR) && docker compose run --rm generator
	@echo
	@echo "If Parquet row counts look inflated, clear stale stream files in"
	@echo "rcd-corp: rm -rf output/parquet/*/stream_*.parquet"

check-rcd: ## Fail fast if rcd-corp's network is absent
	@docker network inspect $${RCD_NETWORK:-rcd-corp_default} >/dev/null 2>&1 \
		|| { echo "rcd-corp's network is missing. Run 'make rcd-up' first."; exit 1; }

# ---------------------------------------------------------------- core slice
compose/.env:
	@cp compose/.env.example compose/.env
	@echo "Created compose/.env from the example. Lab-only defaults; edit if needed."

core-up: compose/.env check-rcd ## Start the core slice and WAIT until Trino can serve queries
	$(COMPOSE_CORE) up -d
	@TRINO_URL=$(TRINO_URL) ./scripts/wait_for_trino.sh

core-down: ## Stop the core slice (volumes kept)
	$(COMPOSE_CORE) down

core-reset: ## Stop the core slice AND destroy its volumes
	$(COMPOSE_CORE) down -v

core-logs: ## Follow the core slice's logs
	$(COMPOSE_CORE) logs -f

ps: ## Show container status and memory use
	@$(COMPOSE_CORE) ps
	@echo
	@docker stats --no-stream --format '{{.Name}}\t{{.MemUsage}}' | sort

config: compose/.env ## Validate every compose file
	@$(COMPOSE_CORE) config -q && echo "core: valid"

# ------------------------------------------------------------------ bootstrap
bootstrap: compose/.env ## Idempotent: S3 bucket + Lakekeeper bootstrap + warehouse
	$(COMPOSE_CORE) --profile tools run --rm --build bootstrap

# ----------------------------------------------------------- the Phase 0 gate
spike: compose/.env ## Phase 0 cross-engine write proof; exits non-zero on failure
	$(COMPOSE_CORE) --profile tools run --rm --build spike

# ----------------------------------------------------------------------- tests
# Tiers are defined by the infrastructure they need, not by what they assert.
test: test-dags test-dbt-unit ## Tier 1 + 2 -- the gate for every story

test-dags: ## Tier 1: needs nothing
	@echo "not yet implemented -- EPIC-03 (OSS-047)"

test-dbt-unit: ## Tier 2: needs the core slice
	@echo "not yet implemented -- EPIC-04"

test-dbt: ## Tier 3: needs live demo data
	@echo "not yet implemented -- EPIC-04"

smoke: ## Tier 3: real DAG execution inside the Airflow container
	@echo "not yet implemented -- EPIC-03"
