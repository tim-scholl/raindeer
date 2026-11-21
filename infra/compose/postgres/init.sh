#!/bin/bash
# First-start initialisation: one role and database per service, pgvector in the app databases.
# Passwords are passed as psql variables and quoted by psql (:'var'), never pasted into SQL.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v raindeer_pw="$RAINDEER_DB_PASSWORD" \
  -v litellm_pw="$LITELLM_DB_PASSWORD" \
  -v keycloak_pw="$KEYCLOAK_DB_PASSWORD" \
  -v langfuse_pw="$LANGFUSE_DB_PASSWORD" <<'SQL'
CREATE ROLE raindeer LOGIN PASSWORD :'raindeer_pw';
CREATE ROLE litellm LOGIN PASSWORD :'litellm_pw';
CREATE ROLE keycloak LOGIN PASSWORD :'keycloak_pw';
CREATE ROLE langfuse LOGIN PASSWORD :'langfuse_pw';

CREATE DATABASE raindeer OWNER raindeer;
CREATE DATABASE raindeer_test OWNER raindeer;
-- The showcase's live stack (`just live`), beside the demo's raindeer.
CREATE DATABASE raindeer_live OWNER raindeer;
CREATE DATABASE litellm OWNER litellm;
CREATE DATABASE keycloak OWNER keycloak;
CREATE DATABASE langfuse OWNER langfuse;

-- Each role connects only to its own databases (owners keep CONNECT).
REVOKE CONNECT ON DATABASE raindeer, raindeer_test, raindeer_live, litellm, keycloak, langfuse FROM PUBLIC;

\connect raindeer
CREATE EXTENSION IF NOT EXISTS vector;

\connect raindeer_test
CREATE EXTENSION IF NOT EXISTS vector;

\connect raindeer_live
CREATE EXTENSION IF NOT EXISTS vector;
SQL
