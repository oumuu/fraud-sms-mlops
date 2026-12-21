#!/usr/bin/env bash
# Crée un VRAI utilisateur « data-scientist » (certificat signé par le cluster) et son kubeconfig,
set -euo pipefail
cd "$(dirname "$0")"
USER_NAME=data-scientist
openssl genrsa -out "$USER_NAME.key" 2048 2>/dev/null
openssl req -new -key "$USER_NAME.key" -out "$USER_NAME.csr" -subj "/CN=$USER_NAME/O=data-science"

kubectl delete csr "$USER_NAME" --ignore-not-found >/dev/null
cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: certificates.k8s.io/v1
kind: CertificateSigningRequest
metadata:
  name: $USER_NAME
spec:
  request: $(base64 < "$USER_NAME.csr" | tr -d '\n')
  signerName: kubernetes.io/kube-apiserver-client
  expirationSeconds: 604800
  usages: [client auth]
EOF
kubectl certificate approve "$USER_NAME" >/dev/null
for _ in $(seq 1 20); do
  CERT=$(kubectl get csr "$USER_NAME" -o jsonpath='{.status.certificate}')
  [[ -n "$CERT" ]] && break; sleep 1
done
echo "$CERT" | base64 -d > "$USER_NAME.crt"

CLUSTER=$(kubectl config view --minify -o jsonpath='{.clusters[0].name}')
SERVER=$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}')
CA=$(kubectl config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority-data}')
if [[ -z "$CA" ]]; then
  CA_FILE=$(kubectl config view --raw --minify -o jsonpath='{.clusters[0].cluster.certificate-authority}')
  CA=$(base64 < "$CA_FILE" | tr -d '\n')
fi
OUT="kubeconfig-$USER_NAME"
cat > "$OUT" <<EOF
apiVersion: v1
kind: Config
clusters:
- name: $CLUSTER
  cluster: { server: $SERVER, certificate-authority-data: $CA }
users:
- name: $USER_NAME
  user:
    client-certificate-data: $(base64 < "$USER_NAME.crt" | tr -d '\n')
    client-key-data: $(base64 < "$USER_NAME.key" | tr -d '\n')
contexts:
- name: $USER_NAME@$CLUSTER
  context: { cluster: $CLUSTER, user: $USER_NAME, namespace: production }
current-context: $USER_NAME@$CLUSTER
EOF
rm -f "$USER_NAME.csr" "$USER_NAME.crt"
echo "kubeconfig créé : security/rbac/$OUT"
