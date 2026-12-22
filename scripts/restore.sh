#!/bin/sh
# Brings a backup into a new, empty system: scripts/restore.sh backups/2026-01-31T02-00-00Z
# Use the .env of the old system. It refuses a database that already holds tables.
set -eu
folder="$(cd "${1:?name the folder of the backup}" && pwd)"
cd "$(dirname "$0")/.."
(cd "$folder" && sha256sum --check --quiet SHA256SUMS)
docker compose up -d --wait postgres objectstore
tables="$(docker compose exec -T postgres psql -U postgres -d workpulse -qAt \
  -c "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'")"
if [ "$tables" != 0 ]; then
  echo "This system already holds $tables tables, so nothing was changed." >&2
  exit 1
fi
docker compose exec -T postgres pg_restore -U postgres -d workpulse \
  --single-transaction --exit-on-error < "$folder/database.dump"
docker compose run --rm -T --no-deps api python -m app.core.file_backup import < "$folder/files.tar"
echo "Restored. Start everything with: docker compose up -d --wait"
