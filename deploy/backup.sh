#!/bin/sh
# Sauvegarde PostgreSQL : /backups/dowsonbost-AAAA-MM-JJ_HHMMSS.sql.gz, une par jour.
# Chaque copie est aussitôt restaurée dans une base jetable : une copie jamais relue peut être inutilisable.
# Base du docker-compose : connexion via PGHOST / PGUSER / PGPASSWORD / PGDATABASE.
# Base distante (Neon) : BACKUP_DATABASE_URL=postgresql://… (prioritaire).
#
#   docker compose exec backup sh /backup.sh maintenant           # une sauvegarde tout de suite
#   docker compose exec backup sh /backup.sh restaurer FICHIER    # voir deploy/README.md
#
# En cas d'échec : fichier ECHEC (copie) ou ECHEC_RESTAURATION (relecture) dans /backups. L'appli prévient
# ADMIN_EMAIL, et un nouvel essai a lieu après 1 heure.
set -eu
DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL="${BACKUP_INTERVAL_SECONDS:-86400}"
mkdir -p "$DIR"

# L'adresse complète si la base est distante, sinon la base des variables PG….
base() {
  printf '%s' "${BACKUP_DATABASE_URL:-dbname=${PGDATABASE:-dowsonbost}}"
}

accounts() { # accounts CONNEXION
  psql "$1" -X -A -t -c "SELECT count(*) FROM users"
}

save() { # save NOM : écrit le chemin de la copie dans FILE
  FILE="$DIR/$1-$(date -u +%Y-%m-%d_%H%M%S).sql.gz"
  # Sans pipe : un échec de pg_dump n'est pas masqué par gzip.
  # Les offres préparées à l'avance sont relues sur les sites : inutile de les garder.
  if pg_dump "$(base)" --no-owner --no-privileges \
    --exclude-table-data=job_offers --exclude-table-data=offer_links \
    --exclude-table-data=offer_sources --file="${FILE}.sql.part" \
    && gzip -c "${FILE}.sql.part" > "${FILE}.part"; then
    rm -f "${FILE}.sql.part"
    mv "${FILE}.part" "${FILE}"
    return 0
  fi
  rm -f "${FILE}.sql.part" "${FILE}.part"
  return 1
}

# Restaure la copie dans un PostgreSQL jetable, puis compare le nombre de comptes.
check() { # check FICHIER
  gzip -t "$1" || return 1
  work="$(mktemp -d /tmp/verification.XXXXXX)"
  chown postgres "$work"
  found=""
  if su -s /bin/sh postgres -c "PATH='$PATH'; initdb -D '$work/base' -U postgres -A trust -E UTF8 >/dev/null \
      && pg_ctl -D '$work/base' -w -l '$work/journal' -o \"-c listen_addresses='' -c unix_socket_directories='$work' -c fsync=off -c shared_buffers=16MB -c max_connections=5\" start >/dev/null"; then
    copy="host=$work user=postgres dbname=postgres"
    # Sans les variables PG… de la vraie base.
    found="$(
      unset PGHOST PGPORT PGUSER PGPASSWORD PGDATABASE
      gunzip -c "$1" | psql "$copy" -X -q -1 -v ON_ERROR_STOP=1 >/dev/null && accounts "$copy"
    )" || found=""
    su -s /bin/sh postgres -c "PATH='$PATH'; pg_ctl -D '$work/base' -m immediate stop >/dev/null" || true
  fi
  rm -rf "$work"
  [ -n "$found" ] || return 1
  # Une copie vide alors que le site a des comptes n'est pas une sauvegarde.
  if [ "$found" -eq 0 ] && [ "$(accounts "$(base)")" -gt 0 ]; then
    return 1
  fi
  echo "Restauration vérifiée : $found compte(s) dans la copie."
}

backup() {
  if ! save dowsonbost; then
    touch "$DIR/ECHEC"
    echo "Sauvegarde ÉCHOUÉE" >&2
    return 1
  fi
  rm -f "$DIR/ECHEC"
  echo "Sauvegarde OK : ${FILE}"
  if ! check "$FILE"; then
    touch "$DIR/ECHEC_RESTAURATION"
    echo "Restauration de la copie ÉCHOUÉE : ${FILE}" >&2
    return 1
  fi
  rm -f "$DIR/ECHEC_RESTAURATION"
  # Seulement après une copie vérifiée : une panne qui dure n'efface pas les dernières bonnes copies.
  find "$DIR" \( -name 'dowsonbost-*.sql.gz*' -o -name 'avant-restauration-*.sql.gz*' \) -mtime "+${KEEP_DAYS}" -delete
}

restore() { # restore FICHIER
  file="$DIR/$(basename "$1")"
  [ -f "$file" ] || { echo "Fichier introuvable : $file" >&2; exit 1; }
  echo "Relecture de la copie dans une base jetable…"
  check "$file" || { echo "Cette copie est abîmée : rien n'a été changé." >&2; exit 1; }
  # Ce que contient la base maintenant reste récupérable.
  save avant-restauration || { echo "La base actuelle n'a pas pu être copiée : rien n'a été changé." >&2; exit 1; }
  echo "Base actuelle copiée : ${FILE}"
  # En une seule fois : si une ligne échoue, la base reste comme avant.
  if { echo "SET lock_timeout = '15s'; SET client_min_messages = warning; DROP SCHEMA public CASCADE; CREATE SCHEMA public;"; gunzip -c "$file"; } \
    | psql "$(base)" -X -q -1 -v ON_ERROR_STOP=1 >/dev/null; then
    echo "Base restaurée : $(accounts "$(base)") compte(s)."
  else
    echo "Restauration ÉCHOUÉE : la base est restée comme avant. Avez-vous arrêté api, worker et scheduler ?" >&2
    exit 1
  fi
}

case "${1:-}" in
  restaurer) restore "${2:?Indiquez le fichier, par exemple dowsonbost-2027-01-31_020000.sql.gz}" ;;
  maintenant) backup ;;
  *)
    while true; do
      if backup; then PAUSE="$INTERVAL"; else PAUSE=3600; fi
      sleep "$PAUSE"
    done
    ;;
esac
