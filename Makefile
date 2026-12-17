UV ?= uv
# Load the repository-root .env when it exists. Without --env-file, Docker Compose would look for
# .env next to infra/compose.db.yaml instead. CI has no .env and passes values as environment.
ENV_FILE_ARG := $(if $(wildcard .env),--env-file .env,)
DOCKER_COMPOSE ?= docker compose $(ENV_FILE_ARG) -f infra/compose.db.yaml

.PHONY: db-up db-down db-reset migrate db-test seed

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
