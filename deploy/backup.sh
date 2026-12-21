#!/bin/sh
# Sauvegarde PostgreSQL : /backups/dowsonbost-AAAA-MM-JJ_HHMM.sql.gz, une par jour.
# Restaurer (base vide) :
#   gunzip -c backups/FICHIER.sql.gz | docker compose exec -T db psql -U dowsonbost dowsonbost
set -eu
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
mkdir -p /backups
while true; do
  STAMP="$(date -u +%Y-%m-%d_%H%M)"
  FILE="/backups/dowsonbost-${STAMP}.sql.gz"
  if pg_dump --no-owner --no-privileges | gzip > "${FILE}.part"; then
    mv "${FILE}.part" "${FILE}"
    echo "Sauvegarde OK : ${FILE}"
  else
    echo "Sauvegarde ÉCHOUÉE (fichier partiel : ${FILE}.part)" >&2
  fi
  find /backups -name 'dowsonbost-*.sql.gz*' -mtime "+${KEEP_DAYS}" -delete
  sleep "${INTERVAL}"
done
