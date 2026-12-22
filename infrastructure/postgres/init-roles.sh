#!/bin/sh
# Creates the two database roles on first start of a local or test database.
#   workpulse_owner  owns the schema and runs migrations
#   workpulse_app    serves the API and worker, and is subject to row-level security
# For a managed database, run the same statements once as the administrator (see docs/DATABASE.md).
set -eu
: "${WP_OWNER_PASSWORD:?}" "${WP_APP_PASSWORD:?}"
psql -v ON_ERROR_STOP=1 -v owner_pw="$WP_OWNER_PASSWORD" -v app_pw="$WP_APP_PASSWORD" \
  -v db="$POSTGRES_DB" --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE workpulse_owner LOGIN PASSWORD :'owner_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
CREATE ROLE workpulse_app LOGIN PASSWORD :'app_pw' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO workpulse_app;
ALTER DATABASE :"db" OWNER TO workpulse_owner;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO workpulse_owner;
GRANT USAGE ON SCHEMA public TO workpulse_app;
SQL
