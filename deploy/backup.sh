#!/bin/sh
# Sauvegarde PostgreSQL : /backups/dowsonbost-AAAA-MM-JJ_HHMM.sql.gz, une par jour.
# Base du docker-compose : connexion via PGHOST / PGUSER / PGPASSWORD / PGDATABASE.
# Base distante (Neon) : BACKUP_DATABASE_URL=postgresql://… (prioritaire).
# Restaurer (base vide) :
#   gunzip -c backups/FICHIER.sql.gz | docker compose exec -T db psql -U dowsonbost dowsonbost
# En cas d'échec : fichier /backups/ECHEC (l'appli prévient ADMIN_EMAIL) et nouvel essai après 1 heure.
set -eu
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
mkdir -p /backups
while true; do
  STAMP="$(date -u +%Y-%m-%d_%H%M)"
  FILE="/backups/dowsonbost-${STAMP}.sql.gz"
  if [ -n "${BACKUP_DATABASE_URL:-}" ]; then
    set -- "${BACKUP_DATABASE_URL}"
  else
    set --
  fi
  # Sans pipe : un échec de pg_dump n'est pas masqué par gzip.
  # Les offres préparées à l'avance sont relues sur les sites : inutile de les garder.
  if pg_dump "$@" --no-owner --no-privileges \
    --exclude-table-data=job_offers --exclude-table-data=offer_links \
    --exclude-table-data=offer_sources --file="${FILE}.sql.part" \
    && gzip -c "${FILE}.sql.part" > "${FILE}.part"; then
    rm -f "${FILE}.sql.part"
    mv "${FILE}.part" "${FILE}"
    rm -f /backups/ECHEC
    PAUSE="${INTERVAL}"
    echo "Sauvegarde OK : ${FILE}"
  else
    rm -f "${FILE}.sql.part" "${FILE}.part"
    touch /backups/ECHEC
    PAUSE=3600
    echo "Sauvegarde ÉCHOUÉE" >&2
  fi
  find /backups -name 'dowsonbost-*.sql.gz*' -mtime "+${KEEP_DAYS}" -delete
  sleep "${PAUSE}"
done
