#!/bin/sh
# Copie chiffrée des sauvegardes hors du serveur, dans un stockage compatible S3 (OVHcloud, Scaleway, Backblaze…).
# Si le serveur brûle ou se fait pirater, ces copies restent. Le stockage ne reçoit que des fichiers illisibles.
#
#   docker compose exec offsite sh /offsite.sh liste
#   docker compose exec offsite sh /offsite.sh recuperer FICHIER    # le remet dans ./backups
#
# En cas d'échec : fichier /backups/ECHEC_COPIE (l'appli prévient ADMIN_EMAIL) et nouvel essai après 1 heure.
set -eu
DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${BACKUP_OFFSITE_KEEP_DAYS:-60}"

if [ -z "${BACKUP_S3_ENDPOINT:-}" ] || [ -z "${BACKUP_S3_BUCKET:-}" ] || [ -z "${BACKUP_S3_ACCESS_KEY:-}" ] \
  || [ -z "${BACKUP_S3_SECRET_KEY:-}" ] || [ -z "${BACKUP_PASSPHRASE:-}" ]; then
  echo "Il manque une ligne BACKUP_S3_… ou BACKUP_PASSPHRASE dans .env." >&2
  touch "$DIR/ECHEC_COPIE"
  exit 1
fi

export RCLONE_CONFIG=/tmp/rclone.conf RCLONE_LOG_LEVEL=ERROR RCLONE_LOW_LEVEL_RETRIES=3
touch "$RCLONE_CONFIG"
export RCLONE_CONFIG_STORE_TYPE=s3 RCLONE_CONFIG_STORE_PROVIDER=Other RCLONE_CONFIG_STORE_NO_CHECK_BUCKET=true
export RCLONE_CONFIG_STORE_ENDPOINT="$BACKUP_S3_ENDPOINT" RCLONE_CONFIG_STORE_REGION="${BACKUP_S3_REGION:-}"
export RCLONE_CONFIG_STORE_ACCESS_KEY_ID="$BACKUP_S3_ACCESS_KEY" RCLONE_CONFIG_STORE_SECRET_ACCESS_KEY="$BACKUP_S3_SECRET_KEY"
export RCLONE_CONFIG_SAFE_TYPE=crypt RCLONE_CONFIG_SAFE_REMOTE="store:$BACKUP_S3_BUCKET/dowsonbost"
export RCLONE_CONFIG_SAFE_FILENAME_ENCRYPTION=off RCLONE_CONFIG_SAFE_DIRECTORY_NAME_ENCRYPTION=false
RCLONE_CONFIG_SAFE_PASSWORD="$(printf '%s' "$BACKUP_PASSPHRASE" | rclone obscure -)"
export RCLONE_CONFIG_SAFE_PASSWORD

send() {
  # cryptcheck relit l'empreinte de chaque fichier envoyé.
  rclone copy "$DIR" safe: --include 'dowsonbost-*.sql.gz' \
    && rclone cryptcheck "$DIR" safe: --one-way --include 'dowsonbost-*.sql.gz' || return 1
  # Les vieilles copies partent seulement s'il en arrive encore de nouvelles.
  if [ -n "$(find "$DIR" -name 'dowsonbost-*.sql.gz' -mtime -2)" ]; then
    rclone delete safe: --min-age "${KEEP_DAYS}d" || return 1
  fi
}

offsite() {
  if ! send; then
    touch "$DIR/ECHEC_COPIE"
    echo "Copie hors du serveur ÉCHOUÉE" >&2
    return 1
  fi
  rm -f "$DIR/ECHEC_COPIE"
  echo "Copie hors du serveur OK : $(date -u +%Y-%m-%dT%H:%MZ)"
}

case "${1:-}" in
  liste) rclone lsl safe: ;;
  recuperer) rclone copy "safe:$(basename "${2:?Indiquez le fichier (voir : liste)}")" "$DIR" && echo "Récupéré dans ./backups." ;;
  maintenant) offsite ;;
  *)
    while true; do
      offsite || true
      sleep 3600
    done
    ;;
esac
