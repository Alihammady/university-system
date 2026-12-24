UV ?= uv
# Load the repository-root .env when it exists. Without --env-file, Docker Compose would look for
# .env next to infra/compose.db.yaml instead. CI has no .env and passes values as environment.
ENV_FILE_ARG := $(if $(wildcard .env),--env-file .env,)
DOCKER_COMPOSE ?= docker compose $(ENV_FILE_ARG) -f infra/compose.db.yaml

.PHONY: db-up db-down db-reset migrate db-test seed api web-install web web-build e2e openapi

# --wait blocks until the healthcheck passes, so migrations never race the first-start bootstrap.
db-up:
	$(DOCKER_COMPOSE) up -d --wait postgres

db-down:
	$(DOCKER_COMPOSE) down

# Destroys the local database volume and re-runs the bootstrap (roles, test database).
db-reset:
	$(DOCKER_COMPOSE) down -v
	$(DOCKER_COMPOSE) up -d --wait postgres

migrate: db-up
	cd backend && $(UV) run alembic upgrade head

# Tests run against the separate <database>_test database, never the development database.
db-test: db-up
	cd backend && $(UV) run pytest -q tests

# Reference data (roles, permissions, settings) and the synthetic university
# (ml/data/synthetic). Idempotent. Fixture users get a password only when
# SEED_USER_PASSWORD is set in .env.
seed: migrate
	cd backend && $(UV) run python -m app.seed all

# Core API on http://localhost:8000 (docs at /api/v1/docs). Reads the repository-root .env.
api:
	cd backend && $(UV) run uvicorn app.main:app --port 8000 --reload

web-install:
	cd frontend && npm ci

# Next.js dev server on http://localhost:3000; /api/v1 is proxied to API_URL.
web:
	cd frontend && npm run dev

web-build:
	cd frontend && npm run build

# Browser tests against a running, freshly seeded stack. E2E_PASSWORD = SEED_USER_PASSWORD.
e2e:
	cd frontend && npx playwright test

# Regenerate contracts/openapi.yaml from the Core API (ADR-006); CI fails when it drifts.
openapi:
	cd backend && $(UV) run python -m app.openapi
