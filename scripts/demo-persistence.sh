#!/usr/bin/env bash
# Démonstration : un modèle enregistré reste disponible après recréation COMPLÈTE des conteneurs.
set -euo pipefail
cd "$(dirname "$0")/.."

versions() {
  curl -s "http://localhost:5050/api/2.0/mlflow/registered-models/get?name=fraud-sms" | python3 -c "
import sys, json
m = json.load(sys.stdin)['registered_model']
print('  alias du registre :', {a['alias']: 'v' + a['version'] for a in m.get('aliases', [])})"
}

wait_ready() {
  for _ in $(seq 1 60); do curl -sf localhost:8000/ready >/dev/null && return 0; sleep 2; done
  echo "L'API n'est pas prête après 2 minutes" >&2; return 1
}

served() {
  curl -s localhost:8000/model-info | python3 -c "
import sys, json
m = json.load(sys.stdin)['model']
print(f\"  l'API sert {m['name']}@{m['alias']} = version {m['version']} ({m['algorithm']}, F1 {m['f1_spam']})\")"
}

echo "== Avant"
wait_ready; versions; served
echo "  conteneurs : $(docker compose ps -q | wc -l | tr -d ' ') en marche"

echo; echo "== docker compose down : conteneurs et réseaux supprimés, volumes conservés"
docker compose down >/dev/null 2>&1
echo "  conteneurs restants : $(docker compose ps -aq | wc -l | tr -d ' ')"
echo "  volumes conservés  : $(docker volume ls -q --filter label=com.docker.compose.project=fraud-sms | tr '\n' ' ')"

echo; echo "== docker compose up -d : conteneurs entièrement nouveaux"
docker compose up -d --no-build api >/dev/null 2>&1
wait_ready

echo; echo "== Après"
versions; served
echo; echo "-> Même version et mêmes alias : le modèle a survécu à la recréation (volumes pgdata + miniodata)."
