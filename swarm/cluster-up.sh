#!/usr/bin/env bash
# Cluster Swarm de 5 nœuds sur un seul poste : 3 managers + 2 workers.
set -euo pipefail

DIND_IMAGE="${DIND_IMAGE:-docker:27.4.1-dind}"
ADVERTISE_ADDR="${ADVERTISE_ADDR:-172.17.0.1}"
MANAGERS=(manager-2 manager-3)
WORKERS=(worker-1 worker-2)

state=$(docker info --format '{{.Swarm.LocalNodeState}}')
if [[ "$state" != "active" ]]; then
  echo "==> Initialisation du swarm (advertise-addr $ADVERTISE_ADDR)"
  docker swarm init --advertise-addr "$ADVERTISE_ADDR" >/dev/null
else
  echo "==> Swarm déjà actif"
fi
MANAGER_NODE=$(docker info --format '{{.Swarm.NodeID}}')
TOKEN_MANAGER=$(docker swarm join-token -q manager)
TOKEN_WORKER=$(docker swarm join-token -q worker)

start_node() {
  local name=$1
  if [[ -z "$(docker ps -aq -f name="^${name}$")" ]]; then
    echo "==> Création du nœud $name"
    docker run -d --privileged --name "$name" --hostname "$name" \
      -e DOCKER_TLS_CERTDIR= --restart unless-stopped "$DIND_IMAGE" >/dev/null
  else
    docker start "$name" >/dev/null
  fi
  for _ in $(seq 1 60); do
    docker exec "$name" docker info >/dev/null 2>&1 && return 0
    sleep 1
  done
  echo "Le démon Docker de $name ne démarre pas" >&2
  exit 1
}

join_node() {
  local name=$1 token=$2
  local node_state
  node_state=$(docker exec "$name" docker info --format '{{.Swarm.LocalNodeState}}')
  if [[ "$node_state" == "active" ]]; then
    echo "    $name est déjà dans le swarm"
    return
  fi
  docker exec "$name" docker swarm leave --force >/dev/null 2>&1 || true
  docker exec "$name" docker swarm join --token "$token" "$ADVERTISE_ADDR:2377" >/dev/null
  echo "    $name a rejoint le swarm"
}

for m in "${MANAGERS[@]}"; do start_node "$m"; join_node "$m" "$TOKEN_MANAGER"; done
for w in "${WORKERS[@]}"; do start_node "$w"; join_node "$w" "$TOKEN_WORKER"; done

echo "==> Étiquettes de placement"
docker node update --label-add storage=true --label-add edge=true "$MANAGER_NODE" >/dev/null
for w in "${WORKERS[@]}"; do docker node update --label-add compute=true "$w" >/dev/null; done

echo
docker node ls
