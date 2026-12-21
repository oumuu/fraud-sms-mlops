#!/usr/bin/env bash
# Crée les Secrets Kubernetes à partir des fichiers locaux de secrets/ (make secrets).
set -euo pipefail
cd "$(dirname "$0")/.."
s() { cat "secrets/$1"; }

apply_secret() {
  local ns=$1 name=$2; shift 2
  kubectl -n "$ns" create secret generic "$name" "$@" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  echo "  secret $ns/$name"
}

echo "Création des Secrets :"
apply_secret mlops postgres-credentials --from-literal=password="$(s postgres_password.txt)"
apply_secret mlops minio-credentials \
  --from-literal=root-user="$(s minio_root_user.txt)" \
  --from-literal=root-password="$(s minio_root_password.txt)"
for ns in staging production; do
  apply_secret "$ns" fraud-sms-secrets --from-literal=admin-token="$(s admin_token.txt)"
done
apply_secret monitoring grafana-admin \
  --from-literal=admin-user=admin \
  --from-literal=admin-password="$(s grafana_admin_password.txt)"
