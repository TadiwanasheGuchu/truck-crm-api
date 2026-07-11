#!/usr/bin/env bash
# Nightly Postgres backup. Run from cron on the host:
#   0 2 * * * /opt/truck-crm/scripts/backup.sh >> /var/log/truck-crm-backup.log 2>&1
# Requires: pg_dump on PATH, DATABASE_URL or PG* env vars set.
# To push to object storage, configure rclone and set BACKUP_REMOTE
# (e.g. "r2:truck-crm-backups").
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-/var/backups/truck-crm}"
DATABASE_URL="${DATABASE_URL:?DATABASE_URL must be set}"
KEEP_DAYS="${KEEP_DAYS:-14}"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
FILE="$BACKUP_DIR/truck_crm-$STAMP.dump"

mkdir -p "$BACKUP_DIR"
# custom format: compressed, restorable table-by-table with pg_restore
pg_dump --format=custom --no-owner --dbname="${DATABASE_URL/postgresql+psycopg2/postgresql}" \
  --file="$FILE"
echo "backup written: $FILE ($(du -h "$FILE" | cut -f1))"

if [ -n "${BACKUP_REMOTE:-}" ]; then
  rclone copy "$FILE" "$BACKUP_REMOTE/"
  echo "backup uploaded to $BACKUP_REMOTE"
fi

find "$BACKUP_DIR" -name 'truck_crm-*.dump' -mtime +"$KEEP_DAYS" -delete
