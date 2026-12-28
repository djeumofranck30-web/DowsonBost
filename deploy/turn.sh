#!/bin/sh
# Relais des entretiens vidéo : il fait passer l'image et le son quand un réseau bloque la connexion directe.
set -eu

# Sans secret, n'importe qui pourrait se servir du relais.
if [ -z "${TURN_SECRET:-}" ]; then
  echo "TURN_SECRET manquant dans .env : le relais ne démarre pas." >&2
  exit 1
fi

set -- --use-auth-secret "--static-auth-secret=$TURN_SECRET" "--realm=$TURN_REALM" \
  --listening-port=3478 --min-port=49160 --max-port=49260 --fingerprint --no-tls \
  --no-multicast-peers --no-tcp-relay --user-quota=8 --total-quota=100 --log-file=stdout
if [ -n "${TURN_EXTERNAL_IP:-}" ]; then
  set -- "$@" "--external-ip=$TURN_EXTERNAL_IP"
fi
# Le relais ne mène jamais au réseau interne du serveur.
for range in 0.0.0.0-0.255.255.255 10.0.0.0-10.255.255.255 100.64.0.0-100.127.255.255 127.0.0.0-127.255.255.255 \
  169.254.0.0-169.254.255.255 172.16.0.0-172.31.255.255 192.168.0.0-192.168.255.255 ::1 \
  fc00::-fdff:ffff:ffff:ffff:ffff:ffff:ffff:ffff fe80::-febf:ffff:ffff:ffff:ffff:ffff:ffff:ffff; do
  set -- "$@" "--denied-peer-ip=$range"
done
exec turnserver "$@"
