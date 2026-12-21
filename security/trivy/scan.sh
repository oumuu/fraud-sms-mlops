#!/usr/bin/env bash
# Rapports Trivy AVANT / APRÈS correction (sévérités HIGH et CRITICAL).
set -euo pipefail
cd "$(dirname "$0")/../.."
TAG=${APP_TAG:-1.0.0-local}
REG=${REGISTRY:-localhost:5001}
OUT=security/trivy/reports
TRIVY_IMAGE=aquasec/trivy:0.77.0
mkdir -p "$OUT" "$HOME/.cache/trivy"

trivy() {
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$HOME/.cache/trivy:/root/.cache/" \
    "$TRIVY_IMAGE" image --quiet --severity HIGH,CRITICAL "$@"
}

scan() {
  echo "==> $1"
  trivy --format table "$1" > "$OUT/$2.txt" || true
  trivy --format json "$1" > "$OUT/$2.json" || true
  python3 - "$OUT/$2.json" <<'EOF'
import json, sys, collections
data = json.load(open(sys.argv[1]))
c = collections.Counter(v["Severity"] for r in data.get("Results", []) for v in r.get("Vulnerabilities") or [])
print(f"    CRITICAL={c.get('CRITICAL', 0)}  HIGH={c.get('HIGH', 0)}")
EOF
}

docker image inspect fraud-sms-api:naive >/dev/null 2>&1 || docker build -q -f docker/api.naive.Dockerfile -t fraud-sms-api:naive .
scan fraud-sms-api:naive                          avant-api-naive
scan "$REG/fraud-sms-api:$TAG"                    apres-api
scan "$REG/fraud-sms-trainer:$TAG"                apres-trainer
scan "$REG/fraud-sms-mlflow:${MLFLOW_IMAGE_TAG:-3.18.2-1}" apres-mlflow
echo "Rapports : $OUT/ (les .txt sont à joindre au rapport)"
