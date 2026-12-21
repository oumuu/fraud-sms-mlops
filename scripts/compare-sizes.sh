#!/usr/bin/env bash
# Compare la taille de l'image naïve et de l'image optimisée de l'API (tableau pour le rapport).
set -euo pipefail
cd "$(dirname "$0")/.."
TAG=${APP_TAG:-1.0.0-local}
OPT="${REGISTRY:-localhost:5001}/fraud-sms-api:$TAG"
docker build -q -f docker/api.naive.Dockerfile -t fraud-sms-api:naive . >/dev/null
docker image inspect "$OPT" >/dev/null 2>&1 || docker build -q -f docker/api.Dockerfile -t "$OPT" . >/dev/null

naive=$(docker image inspect fraud-sms-api:naive --format '{{.Size}}')
opt=$(docker image inspect "$OPT" --format '{{.Size}}')
python3 - "$naive" "$opt" <<'EOF'
import sys
naive, opt = (int(x) for x in sys.argv[1:3])
gain = 100 * (1 - opt / naive)
print(f"| Image | Taille |\n|---|---|")
print(f"| naïve (python:3.12, 1 étape, root) | {naive / 1e6:.0f} Mo |")
print(f"| optimisée (slim, multi-stage, non root) | {opt / 1e6:.0f} Mo |")
print(f"\nGain : {gain:.0f} % plus légère")
EOF
docker images --format 'table {{.Repository}}:{{.Tag}}\t{{.Size}}' | grep -E "REPOSITORY|fraud-sms-api"
