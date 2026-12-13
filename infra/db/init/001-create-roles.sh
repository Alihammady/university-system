#!/usr/bin/env bash
set -eu

: "${APP_MIGRATOR_PASSWORD:?APP_MIGRATOR_PASSWORD is required}"
: "${APP_API_PASSWORD:?APP_API_PASSWORD is required}"
: "${APP_WORKER_PASSWORD:?APP_WORKER_PASSWORD is required}"
: "${APP_READONLY_PASSWORD:?APP_READONLY_PASSWORD is required}"

psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=ON_ERROR_STOP=1 \
  --set=migrator_password="$APP_MIGRATOR_PASSWORD" \
  --set=api_password="$APP_API_PASSWORD" \
  --set=worker_password="$APP_WORKER_PASSWORD" \
  --set=readonly_password="$APP_READONLY_PASSWORD" <<'SQL'
SELECT format(
    'CREATE ROLE app_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
    :'migrator_password'
) WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_migrator') \gexec
SELECT format(
    'CREATE ROLE app_api LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
    :'api_password'
) WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_api') \gexec
SELECT format(
    'CREATE ROLE app_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
    :'worker_password'
) WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_worker') \gexec
SELECT format(
    'CREATE ROLE app_readonly LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD %L',
    :'readonly_password'
) WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_readonly') \gexec

ALTER DATABASE university OWNER TO app_migrator;
REVOKE ALL ON DATABASE university FROM PUBLIC;
GRANT CONNECT ON DATABASE university TO app_migrator, app_api, app_worker, app_readonly;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- pgvector is not a trusted extension in PostgreSQL 16; install it during privileged bootstrap.
CREATE EXTENSION IF NOT EXISTS vector;
SQL
