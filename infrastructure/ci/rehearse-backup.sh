#!/usr/bin/env bash
set -euo pipefail
project=${1:?}
[[ "$project" == shop-ci-* ]]
compose=(docker compose -p "$project" --env-file "$2" -f docker-compose.yml \
  -f frontend/tests/security-e2e.compose.yml -f infrastructure/ci/compose.yml)
for database in users products orders payments delivery notifications support; do
  dump="$3/$database.dump"
  "${compose[@]}" exec -T "postgres-$database" sh -ec \
    'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$dump"
  "${compose[@]}" exec -T "postgres-$database" pg_restore --list <"$dump" >/dev/null
  "${compose[@]}" exec -T "postgres-$database" sh -ec \
    'createdb -U "$POSTGRES_USER" shop_ci_restore && pg_restore --exit-on-error -U "$POSTGRES_USER" -d shop_ci_restore' <"$dump"
  source_revision="$("${compose[@]}" exec -T "postgres-$database" sh -ec \
    'psql -XAtq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version_num FROM alembic_version"')"
  restored_revision="$("${compose[@]}" exec -T "postgres-$database" sh -ec \
    'psql -XAtq -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d shop_ci_restore -c "SELECT version_num FROM alembic_version"')"
  [[ -n "$source_revision" && "$source_revision" == "$restored_revision" ]]
  echo "$database backup restored with the expected migration revision"
done
