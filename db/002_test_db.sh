#!/bin/bash
# Creates the separate test database (docs/TESTING.md §3). Runs once, on a fresh db volume.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
  CREATE DATABASE bustruth_test;
EOSQL
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname bustruth_test -c "CREATE EXTENSION IF NOT EXISTS postgis;"
