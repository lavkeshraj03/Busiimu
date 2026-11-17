#!/bin/sh
set -eu
# Runs only on initial creation of the PostgreSQL data volume. No shell tracing.
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set=ON_ERROR_STOP=1   --set=runtime_password="$RUNTIME_DATABASE_PASSWORD" --set=database_name="$POSTGRES_DB" <<'SQL'
CREATE ROLE busiimu_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD :'runtime_password';
REVOKE ALL ON DATABASE :"database_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"database_name" TO busiimu_runtime;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
