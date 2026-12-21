#!/usr/bin/env bash
# Traçabilité de la version en production : commit -> image -> exécution MLflow -> données.
set -euo pipefail
cd "$(dirname "$0")/.."
MLFLOW=${1:-${MLFLOW_URL:-http://mlflow.127.0.0.1.nip.io}}
VALUES=helm/fraud-sms/values-production.yaml
TAG=$(python3 scripts/gitops_set.py "$VALUES" --get production.stable.tag)
SHA=${TAG##*-}
REPO=$(grep -m1 'repository: ghcr.io' helm/fraud-sms/values.yaml | awk '{print $2}')

echo "1. Git        : values-production.yaml demande l'image $TAG"
echo "               commit $SHA : $(git log -1 --format='%h %an %ad « %s »' --date=short "$SHA" 2>/dev/null || echo 'introuvable localement')"
echo "2. Image      : $REPO:$TAG"
curl -s "$MLFLOW/api/2.0/mlflow/registered-models/alias?name=fraud-sms&alias=champion" | python3 -c "
import json, sys
mv = json.load(sys.stdin).get('model_version', {})
tags = {t['key']: t['value'] for t in mv.get('tags', [])}
print(f\"3. MLflow     : fraud-sms@champion = version {mv.get('version')} (run {mv.get('run_id')})\")
print(f\"               algorithme {tags.get('algorithm')}, F1 spam {tags.get('f1_spam')}, entraîné le {tags.get('trained_at')}\")
print(f\"               commit du modèle {tags.get('git_sha')}, image d'entraînement {tags.get('image_tag')}\")
print(f\"4. Données    : sha256 {tags.get('data_sha256')}\")
print( '               = data/sms_fr.csv + data/raw/SMSSpamCollection au commit ci-dessus')
"
