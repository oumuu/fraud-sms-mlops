#!/usr/bin/env bash
# Génère les secrets locaux dans secrets/ (dossier ignoré par Git).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p secrets

gen() {
  local file="secrets/$1"
  if [[ -s "$file" ]]; then
    echo "  existe déjà : $file"
  else
    printf '%s' "$2" > "$file"
    echo "  créé        : $file"
  fi
  chmod 644 "$file"
}

rand() { LC_ALL=C tr -dc 'A-Za-z0-9' < /dev/urandom | head -c "${1:-32}"; }

echo "Génération des secrets locaux :"
gen postgres_password.txt   "$(rand 32)"
gen minio_root_user.txt     "mlflow-$(rand 8)"
gen minio_root_password.txt "$(rand 40)"
gen admin_token.txt         "$(rand 48)"
gen jupyter_token.txt       "$(rand 32)"
gen grafana_admin_password.txt "$(rand 24)"
echo "OK. Ne commitez jamais le dossier secrets/ (il est dans .gitignore)."
