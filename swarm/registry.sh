#!/usr/bin/env bash
# Registre d'images du cluster : un service Swarm sur le nœud « storage » (le poste).
set -euo pipefail

REGISTRY_HOST="${ADVERTISE_ADDR:-172.17.0.1}"
NODES=(manager-2 manager-3 worker-1 worker-2)

if docker service inspect registry >/dev/null 2>&1 \
   && [[ "$(docker service inspect registry --format '{{range .Endpoint.Ports}}{{.PublishMode}}{{end}}')" == "host" ]]; then
  echo "Service registry déjà présent"
else
  docker service rm registry >/dev/null 2>&1 || true
  docker compose -p fraud-sms stop registry >/dev/null 2>&1 || true
  docker volume create fraud-sms_registrydata >/dev/null
  docker service create --name registry --detach=false \
    --publish published=5001,target=5000,mode=host \
    --constraint node.labels.storage==true \
    --mount type=volume,source=fraud-sms_registrydata,target=/var/lib/registry \
    --limit-memory 256M \
    registry:2.8.3 >/dev/null
  echo "Service registry créé (port 5001, mode host)"
fi

for n in "${NODES[@]}"; do
  if [[ -n "$(docker exec "$n" docker ps -q -f name='^registry-relay$')" ]]; then
    echo "    relais déjà actif sur $n"
    continue
  fi
  docker exec "$n" docker rm -f registry-relay >/dev/null 2>&1 || true
  docker exec "$n" docker run -d --name registry-relay --network host --restart unless-stopped \
    alpine/socat:1.8.0.1 TCP-LISTEN:5001,fork,reuseaddr "TCP:${REGISTRY_HOST}:5001" >/dev/null
  echo "    relais localhost:5001 -> ${REGISTRY_HOST}:5001 sur $n"
done

for _ in $(seq 1 20); do
  curl -fsS --max-time 3 http://localhost:5001/v2/ >/dev/null 2>&1 && break
  sleep 1
done
echo "Contrôle depuis worker-1 : $(docker exec worker-1 wget -qO- -T 5 http://127.0.0.1:5001/v2/_catalog || echo 'injoignable')"
