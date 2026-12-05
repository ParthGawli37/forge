#!/bin/sh
# Runs once when the local Postgres container first initialises its data directory.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_user="$APP_DB_USER" -v app_password="$APP_DB_PASSWORD" \
  -f /forge-db-scripts/create_app_role.sql
