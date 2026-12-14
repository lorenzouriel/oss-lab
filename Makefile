# RCD Commerce Lakehouse - stack control (PLAN.md 11.4)
SHELL := /bin/bash
STACKS := infrastructure ingestion processing analytics governance observability
COMPOSE = docker compose --env-file .env -f docker/$*/docker-compose.yml
ALL_FILES = $(foreach s,$(STACKS),-f docker/$(s)/docker-compose.yml)

.DEFAULT_GOAL := help
.PHONY: help env preflight networks hosts up down ps

help: ## Show the available targets
	@grep -hE '^[a-zA-Z_%-]+:.*?## ' $(MAKEFILE_LIST) | sort | awk -F':.*?## ' '{printf "  %-24s %s\n", $$1, $$2}'
	@echo "  stacks: $(STACKS)"

env: ## Create .env from the template if it is missing
	@test -f .env || { cp .env.example .env; echo "created .env - fill it in"; }

preflight: ## Check Docker, Compose and VM capacity
	@./scripts/preflight.sh

networks: ## Create the shared external Docker networks
	@./scripts/create-networks.sh

hosts: ## Print the hosts-file entries for the dev hostnames
	@./scripts/render-hosts.sh

up-%: ## up-<stack>: start one stack
	$(COMPOSE) up -d

down-%: ## down-<stack>: stop one stack
	$(COMPOSE) down

logs-%: ## logs-<stack>: follow one stack's logs
	$(COMPOSE) logs -f --tail=100

config-%: ## config-<stack>: render and validate one stack
	$(COMPOSE) config

up: networks ## Start every stack
	@for s in $(STACKS); do $(MAKE) up-$$s; done

down: ## Stop every stack, in reverse order
	@for s in $$(echo $(STACKS) | tr ' ' '\n' | tac); do $(MAKE) down-$$s; done

ps: ## List this project's containers
	@docker compose --env-file .env $(ALL_FILES) ps

verify-catalog: ## Phase 2 gate: prove the Iceberg REST Catalog commits a table
	@docker run --rm --network rcd-backbone \
	  -e S3_ACCESS_KEY -e S3_SECRET_KEY --env-file .env \
	  -v "$(CURDIR)/scripts:/scripts:ro" \
	  python:3.12-alpine python -I /scripts/verify_catalog.py

superset-trino: ## Register Trino as a Superset database (idempotent)
	@docker exec -e SUPERSET_ADMIN_USER -e SUPERSET_ADMIN_PASSWORD \
	  -e TRINO_HOST -e TRINO_PORT -e TRINO_CATALOG \
	  rcd_superset python /scripts/register_superset_trino.py

verify-telemetry: ## Phase 6 gate: prove telemetry reaches Kafka and the backends
	@./scripts/verify_telemetry.sh
