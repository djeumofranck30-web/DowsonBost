#!/bin/sh
# Copie toutes les données de l'ancienne base (Supabase, ou le PostgreSQL du
# docker-compose) vers la base Neon indiquée par DATABASE_URL dans .env.
# À lancer UNE fois sur le serveur, depuis la racine du dépôt, AVANT de
# démarrer l'appli sur Neon (la base Neon doit être vide).
#
#   SOURCE_DATABASE_URL='postgresql://postgres.xxxx:MOT_DE_PASSE@aws-1-eu-west-3.pooler.supabase.com:5432/postgres' \
#     sh deploy/migrate_to_neon.sh
#
# Supabase : prenez l'URL « Session pooler » (port 5432), pas 6543.
# Neon : prenez l'adresse directe (sans « -pooler » dans le nom d'hôte).
set -eu

: "${SOURCE_DATABASE_URL:?Définissez SOURCE_DATABASE_URL (URL de l ancienne base, mot de passe inclus)}"

# Lit une seule ligne de .env : le fichier est écrit pour Docker, pas pour le shell.
env_value() {
  [ -f .env ] || return 0
  sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r' | sed -e "s/^'\(.*\)'\$/\1/" -e 's/^"\(.*\)"$/\1/'
}
DATABASE_URL="${DATABASE_URL:-$(env_value DATABASE_URL)}"
: "${DATABASE_URL:?DATABASE_URL (adresse Neon) manquant dans .env}"

with_ssl() {
  case "$1" in
    *sslmode=*) printf '%s' "$1" ;;
    *\?*) printf '%s&sslmode=%s' "$1" "$2" ;;
    *) printf '%s?sslmode=%s' "$1" "$2" ;;
  esac
}
SRC="$(with_ssl "$SOURCE_DATABASE_URL" "${SOURCE_SSLMODE:-require}")"
DST="$(with_ssl "$DATABASE_URL" require)"

# Client PostgreSQL 17 dans un conteneur : rien à installer sur le serveur.
pg() {
  docker run --rm -i --network "${MIGRATE_DOCKER_NETWORK:-bridge}" \
    -e SRC="$SRC" -e DST="$DST" -e SQL="${SQL:-}" postgres:17-alpine sh -c "$1"
}
# Résultat d'une requête : query SRC|DST "SELECT …"
query() {
  SQL="$2" pg "psql \"\$$1\" -tA -c \"\$SQL\"" < /dev/null
}

mkdir -p backups
DUMP="backups/source-$(date -u +%Y-%m-%d_%H%M).sql"

echo "1/4 Vérification que la base Neon est vide…"
EXISTING="$(query DST "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public'")"
if [ "$EXISTING" != "0" ]; then
  echo "La base Neon contient déjà $EXISTING tables : arrêt pour ne rien écraser." >&2
  echo "Videz-la (ou créez une nouvelle branche Neon) puis relancez." >&2
  exit 1
fi

echo "2/4 Export des tables de l'ancienne base…"
# Les tables de l'appli sont dans le schéma « public » ; les schémas internes
# de Supabase (auth, storage, realtime…) ne sont pas utilisés par DowsonBost.
pg 'pg_dump "$SRC" --schema=public --no-owner --no-privileges' < /dev/null > "$DUMP"
echo "    → $DUMP ($(wc -c < "$DUMP") octets)"

echo "3/4 Import dans Neon…"
# Le schéma public existe déjà chez Neon : on retire sa création du fichier.
grep -v -e '^CREATE SCHEMA public;$' -e '^COMMENT ON SCHEMA public ' "$DUMP" \
  | pg 'psql "$DST" -q -v ON_ERROR_STOP=1' > /dev/null

echo "4/4 Vérification :"
SRC_USERS="$(query SRC "SELECT COUNT(*) FROM users")"
DST_USERS="$(query DST "SELECT COUNT(*) FROM users")"
echo "    comptes dans l'ancienne base : $SRC_USERS"
echo "    comptes dans Neon            : $DST_USERS"
if [ "$SRC_USERS" != "$DST_USERS" ]; then
  echo "Les nombres diffèrent : vérifiez avant de démarrer." >&2
  exit 1
fi

echo "Terminé. Démarrez : docker compose -f docker-compose.neon.yml up -d --build"
