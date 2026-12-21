#!/usr/bin/env bash
# Sauvegarde de la plateforme Compose :
set -euo pipefail
cd "$(dirname "$0")/.."
PROJECT=fraud-sms
STAMP=$(date +%Y%m%d-%H%M%S)
OUT="backups/$STAMP"
mkdir -p "$OUT"

echo "==> pg_dump de la base mlflow"
docker compose exec -T postgres pg_dump -U mlflow -d mlflow -Fc > "$OUT/mlflow.dump"

for vol in pgdata miniodata; do
  echo "==> archive du volume ${PROJECT}_${vol}"
  docker run --rm -v "${PROJECT}_${vol}:/source:ro" -v "$PWD/$OUT:/backup" busybox:1.37.0 \
    tar czf "/backup/${vol}.tar.gz" -C /source .
done

( cd "$OUT" && shasum -a 256 ./* > SHA256SUMS )
ls -lh "$OUT"
echo "Sauvegarde terminée : $OUT"
