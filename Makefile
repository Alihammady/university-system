UV ?= uv
DOCKER_COMPOSE ?= docker compose -f infra/compose.db.yaml

.PHONY: db-up db-down migrate db-test seed

db-up:
	$(DOCKER_COMPOSE) up -d postgres

db-down:
	$(DOCKER_COMPOSE) down

migrate:
	cd backend && $(UV) run alembic upgrade head

db-test: db-up
	cd backend && $(UV) run pytest -q tests/db

seed:
	@echo "Synthetic seed loader is delivered in the later database seed PR."
