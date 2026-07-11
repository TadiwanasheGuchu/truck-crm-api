#!/usr/bin/env bash
# Restore a backup into a target database (drops and recreates its contents).
#   ./scripts/restore.sh /var/backups/truck-crm/truck_crm-20260711-020000.dump \
#       postgresql://truck_crm:pw@localhost:5432/truck_crm
# For a drill, restore into a scratch database and compare row counts —
# see docs/OPERATIONS.md.
set -euo pipefail

DUMP_FILE="${1:?usage: restore.sh <dump-file> <target-database-url>}"
TARGET_URL="${2:?usage: restore.sh <dump-file> <target-database-url>}"

pg_restore --clean --if-exists --no-owner --dbname="$TARGET_URL" "$DUMP_FILE"
echo "restore complete into $TARGET_URL"
