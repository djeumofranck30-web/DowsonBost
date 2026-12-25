#!/bin/sh
# Copie toutes les données de l'ancienne base (Supabase ou tout autre PostgreSQL)
# vers le PostgreSQL du docker-compose. À lancer UNE fois sur le serveur,
# depuis la racine du dépôt, après `docker compose up -d db` et AVANT de
# démarrer web / api / worker (la base cible doit être vide).
#
#   SOURCE_DATABASE_URL='postgresql://postgres.xxxx:MOT_DE_PASSE@aws-1-eu-west-3.pooler.supabase.com:5432/postgres' \
#     sh deploy/migrate_from_supabase.sh
#
# Prenez le port 5432 (Session pooler ou connexion directe), pas 6543.
set -eu

: "${SOURCE_DATABASE_URL:?Définissez SOURCE_DATABASE_URL (URL de l ancienne base, mot de passe inclus)}"

# Lit une seule ligne de .env : le fichier est écrit pour Docker, pas pour le shell.
env_value() {
  [ -f .env ] || return 0
  sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r' | sed -e "s/^'\(.*\)'\$/\1/" -e 's/^"\(.*\)"$/\1/'
}
POSTGRES_USER="${POSTGRES_USER:-$(env_value POSTGRES_USER)}"
POSTGRES_DB="${POSTGRES_DB:-$(env_value POSTGRES_DB)}"
TARGET_USER="${POSTGRES_USER:-dowsonbost}"
TARGET_DB="${POSTGRES_DB:-dowsonbost}"

case "$SOURCE_DATABASE_URL" in
  *sslmode=*) SRC="$SOURCE_DATABASE_URL" ;;
  *\?*) SRC="${SOURCE_DATABASE_URL}&sslmode=require" ;;
  *) SRC="${SOURCE_DATABASE_URL}?sslmode=require" ;;
esac

mkdir -p backups
DUMP="backups/source-$(date -u +%Y-%m-%d_%H%M).sql"

echo "1/3 Export des tables de l'ancienne base…"
# Les tables de l'appli sont dans le schéma « public » ; les schémas internes
# de Supabase (auth, storage, realtime…) ne sont pas utilisés par DowsonBost.
docker compose run --rm --no-deps -T -e SRC="$SRC" --entrypoint sh backup -c \
  'pg_dump "$SRC" --schema=public --no-owner --no-privileges' > "$DUMP"
echo "    → $DUMP ($(wc -c < "$DUMP") octets)"

echo "2/3 Import dans le PostgreSQL du serveur…"
EXISTING="$(docker compose exec -T db psql -tA -U "$TARGET_USER" -d "$TARGET_DB" \
  -c "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = 'public'")"
if [ "$EXISTING" != "0" ]; then
  echo "La base du serveur contient déjà $EXISTING tables : arrêt pour ne rien écraser." >&2
  echo "Le fichier exporté reste disponible : $DUMP" >&2
  exit 1
fi
# Le schéma public existe déjà dans la base neuve : on retire sa création du fichier.
grep -v -e '^CREATE SCHEMA public;$' -e '^COMMENT ON SCHEMA public ' "$DUMP" \
  | docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U "$TARGET_USER" -d "$TARGET_DB"

echo "3/3 Vérification :"
docker compose exec -T db psql -U "$TARGET_USER" -d "$TARGET_DB" -c 'SELECT COUNT(*) AS comptes FROM users;'

echo "Terminé. Démarrez le reste : docker compose up -d"
