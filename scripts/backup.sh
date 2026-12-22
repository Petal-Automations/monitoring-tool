#!/bin/sh
# Writes the database and all files of the running system into a new folder: scripts/backup.sh [folder]
# The copy holds personal data. Keep it encrypted and away from this server, together with a copy of
# .env in another place: without WP_ENCRYPTION_KEY nobody with a second step can sign in.
set -eu
umask 077
cd "$(dirname "$0")/.."
folder="${1:-backups}/$(date -u +%Y-%m-%dT%H-%M-%SZ)"
mkdir -p "$(dirname "$folder")"
mkdir "$folder.part"
# The database first. A file that is newer than it does no harm, but a missing one would.
docker compose exec -T postgres pg_dump -U postgres -d workpulse --format=custom > "$folder.part/database.dump"
docker compose run --rm -T --no-deps api python -m app.core.file_backup export > "$folder.part/files.tar"
(cd "$folder.part" && sha256sum database.dump files.tar > SHA256SUMS)
# Only a complete backup gets its final name.
mv "$folder.part" "$folder"
echo "$folder"
