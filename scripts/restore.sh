#!/usr/bin/env bash
# Restauration complète depuis une sauvegarde (après suppression des conteneurs ET des volumes).
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=${1:?usage: scripts/restore.sh backups/<horodatage>}
PROJECT=fraud-sms
( cd "$SRC" && shasum -a 256 -c SHA256SUMS )

echo "==> arrêt de la plateforme"
docker compose down

for vol in pgdata miniodata; do
  echo "==> restauration du volume ${PROJECT}_${vol}"
  docker volume rm "${PROJECT}_${vol}" >/dev/null 2>&1 || true
  docker volume create "${PROJECT}_${vol}" >/dev/null
  docker run --rm -v "${PROJECT}_${vol}:/target" -v "$PWD/$SRC:/backup:ro" busybox:1.37.0 \
    sh -c "tar xzf /backup/${vol}.tar.gz -C /target"
done

echo "==> redémarrage"
docker compose up -d
echo "Restauration terminée. Vérifier : curl -s localhost:8000/model-info"
