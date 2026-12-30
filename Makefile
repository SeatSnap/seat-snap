# Same Python version as the Docker images.
export UV_PYTHON := 3.12

COMPOSE  := docker compose --env-file .env -f infra/compose/docker-compose.yml
SERVICES := gateway events inventory booking payments tickets

.PHONY: up down logs ps test test-integration seed up-obs load chaos-broker contracts

up: .env
	$(COMPOSE) up -d --build
	sh scripts/wait-healthy.sh
	$(COMPOSE) run --rm seed

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

ps:
	$(COMPOSE) ps

test:
	@for s in $(SERVICES); do \
	  echo "== $$s"; \
	  (cd services/$$s && uv run ruff check . && uv run mypy app && uv run pytest) || exit 1; \
	done
	@echo "== seatsnap-common"
	@cd services/gateway && uv run pytest ../../libs/seatsnap-common/tests
	@echo "contract tests: added in W1.4 (CI)"

# Needs a running stack (`make up`). Point BASE_URL at another environment if needed.
test-integration:
	uv run --no-project --with-requirements tests/integration/requirements.txt pytest tests/integration -v

seed: .env
	$(COMPOSE) run --rm seed

.env:
	cp .env.example .env

up-obs:
	for net in observability-staging observability-prod; do \
	  docker network inspect $$net >/dev/null 2>&1 || docker network create $$net; \
	done
	docker compose -f ../seatsnap-deploy/observability/docker-compose.yml up -d

load:
	@echo "k6 load test: BE2 fills this in during week 4"

chaos-broker:
	$(COMPOSE) stop redpanda
	sleep 120
	$(COMPOSE) start redpanda

contracts:
	@for s in $(SERVICES); do \
	  (cd services/$$s && uv run python ../../scripts/export_contracts.py $$s) || exit 1; \
	done
