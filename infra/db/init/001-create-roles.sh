#!/usr/bin/env bash
# Privileged bootstrap for the local PostgreSQL container. It runs once, when the data volume
# is first created. It creates the four least-privilege roles (ADR-024), the development
# database and a separate test database, and installs pgvector.
set -eu

: "${APP_MIGRATOR_PASSWORD:?APP_MIGRATOR_PASSWORD is required}"
: "${APP_API_PASSWORD:?APP_API_PASSWORD is required}"
: "${APP_WORKER_PASSWORD:?APP_WORKER_PASSWORD is required}"
: "${APP_READONLY_PASSWORD:?APP_READONLY_PASSWORD is required}"

TEST_DATABASE_NAME="${TEST_DATABASE_NAME:-${POSTGRES_DB}_test}"
case "$TEST_DATABASE_NAME" in
  *_test) ;;
  *) echo "TEST_DATABASE_NAME must end with _test" >&2; exit 1 ;;
esac

# Passwords are read inside psql with \getenv, so they never appear on a command line.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=ON_ERROR_STOP=1 \
  --set=test_database="$TEST_DATABASE_NAME" <<'SQL'
\getenv migrator_password APP_MIGRATOR_PASSWORD
\getenv api_password APP_API_PASSWORD
\getenv worker_password APP_WORKER_PASSWORD
\getenv readonly_password APP_READONLY_PASSWORD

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

SELECT format('CREATE DATABASE %I OWNER app_migrator', :'test_database')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'test_database') \gexec
SQL

for database in "$POSTGRES_DB" "$TEST_DATABASE_NAME"; do
  psql --username "$POSTGRES_USER" --dbname "$database" --set=ON_ERROR_STOP=1 \
    --set=database="$database" <<'SQL'
SELECT format('ALTER DATABASE %I OWNER TO app_migrator', :'database') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'database') \gexec
SELECT format(
    'GRANT CONNECT ON DATABASE %I TO app_migrator, app_api, app_worker, app_readonly',
    :'database'
) \gexec
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- pgvector is not a trusted extension, so a superuser installs it here. The trusted
-- extensions (citext, pgcrypto) are created by the first Alembic migration as app_migrator.
CREATE EXTENSION IF NOT EXISTS vector;
SQL
done
