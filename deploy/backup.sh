#!/bin/sh
# Backup of Orbit's own database (projects, servers, encrypted secrets, history). Run from the repository root:
#   sh deploy/backup.sh
#
#   BACKUP_DIR   where the archives go   (default: ./backups, outside git)
#   KEEP_DAYS    how long to keep them   (default: 14)
#
# What this does NOT save, on purpose: FERNET_KEY. Every secret in the dump is encrypted with it; a backup that sits
# next to its key is not a safeguard. Keep the key OFFLINE, and copy BACKUP_DIR off this machine.
set -eu

cd "$(dirname "$0")/.."
BACKUP_DIR="${BACKUP_DIR:-./backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.prod.yml"
PG_USER="$(grep '^POSTGRES_USER=' .env | cut -d= -f2)"
PG_DB="$(grep '^POSTGRES_DB=' .env | cut -d= -f2)"

mkdir -p "$BACKUP_DIR"
umask 077

echo "[1/2] database -> $BACKUP_DIR/orbit-db-$STAMP.sql.gz"
$COMPOSE exec -T postgres pg_dump -U "${PG_USER:-orbit}" -d "${PG_DB:-orbit}" --no-owner | gzip > "$BACKUP_DIR/orbit-db-$STAMP.sql.gz"

echo "[2/2] pruning archives older than $KEEP_DAYS days"
find "$BACKUP_DIR" -name 'orbit-db-*.sql.gz' -mtime +"$KEEP_DAYS" -delete

[ -s "$BACKUP_DIR/orbit-db-$STAMP.sql.gz" ] && gzip -t "$BACKUP_DIR/orbit-db-$STAMP.sql.gz" || { echo "Database dump is empty or corrupt."; exit 1; }
echo "OK. Copy $BACKUP_DIR off this machine, and keep FERNET_KEY somewhere else."
