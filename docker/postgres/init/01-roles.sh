#!/bin/bash
# Runs once, when the database volume is first created (Postgres' docker-entrypoint-initdb.d).
# To run it again you must delete the volume: docker compose down -v  (this ERASES dev data).
#
# Two roles (D-007):
#   karobar_owner  owns the database and its tables; runs migrations and the test suite.
#   karobar_app    what the running app uses: read/write rows, but cannot create, alter or
#                  drop tables, is not a superuser and cannot bypass row-level security.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    -v owner_pw="$KAROBAR_OWNER_PASSWORD" \
    -v app_pw="$KAROBAR_APP_PASSWORD" <<'SQL'
CREATE ROLE karobar_owner LOGIN CREATEDB PASSWORD :'owner_pw';
CREATE ROLE karobar_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_pw';

ALTER DATABASE karobar OWNER TO karobar_owner;
REVOKE ALL ON DATABASE karobar FROM PUBLIC;
GRANT CONNECT ON DATABASE karobar TO karobar_app;

ALTER SCHEMA public OWNER TO karobar_owner;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO karobar_app;

-- Every table and sequence the owner creates from now on (that is, every migration)
-- is automatically readable and writable by the app role.
ALTER DEFAULT PRIVILEGES FOR ROLE karobar_owner IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO karobar_app;
ALTER DEFAULT PRIVILEGES FOR ROLE karobar_owner IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO karobar_app;
SQL
