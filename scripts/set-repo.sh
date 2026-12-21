#!/usr/bin/env bash
# Change le compte GitHub utilisé par les fichiers de déploiement (dépôt Git suivi par Argo CD,
set -euo pipefail
cd "$(dirname "$0")/.."
NEW=$(echo "${1:?usage: scripts/set-repo.sh <compte-github>}" | tr '[:upper:]' '[:lower:]')
OLD=$(grep -m1 'repository: ghcr.io/' helm/fraud-sms/values.yaml | sed -E 's|.*ghcr.io/([^/]+)/.*|\1|')
[[ "$OLD" == "$NEW" ]] && { echo "Déjà configuré pour $NEW."; exit 0; }

files=$(grep -rlE "(github.com/|ghcr.io/|@)$OLD(/|\b)" helm k8s .github README.md 2>/dev/null || true)
for f in $files; do
  sed -i.bak -E "s#github.com/$OLD/#github.com/$NEW/#g; s#ghcr.io/$OLD/#ghcr.io/$NEW/#g; s#@$OLD\$#@$NEW#g" "$f"
  rm -f "$f.bak"
  echo "  $f"
done
echo "OK : dépôt https://github.com/$NEW/fraud-sms-mlops, images ghcr.io/$NEW/fraud-sms-*"
