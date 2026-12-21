#!/usr/bin/env bash
# Crée les secrets Swarm à partir des fichiers locaux de secrets/ (générés par make secrets).
set -euo pipefail
cd "$(dirname "$0")/.."
for pair in postgres_password minio_root_user minio_root_password admin_token; do
  name="fraud_${pair}"
  if docker secret inspect "$name" >/dev/null 2>&1; then
    echo "  existe déjà : $name"
  else
    docker secret create "$name" "secrets/${pair}.txt" >/dev/null
    echo "  créé        : $name"
  fi
done
docker secret ls
