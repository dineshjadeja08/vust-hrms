#!/bin/sh
set -eu
umask 077
: "${BACKUP_DIR:?Set private off-host backup destination}" "${PGHOST:?}" "${PGDATABASE:?}" "${PGUSER:?}"
export PGSSLMODE=verify-full
tmp=$(mktemp "$BACKUP_DIR/veluno.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
pg_dump --format=custom --no-owner --file="$tmp"
pg_restore --list "$tmp" >/dev/null
mv "$tmp" "$BACKUP_DIR/veluno-$(date -u +%Y%m%dT%H%M%SZ).dump"
