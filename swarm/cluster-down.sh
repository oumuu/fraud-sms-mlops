#!/usr/bin/env bash
# Démonte complètement le cluster de démonstration (stack, registre, nœuds dind, swarm).
set -uo pipefail
docker stack rm fraud 2>/dev/null
docker service rm registry 2>/dev/null
sleep 5
for n in manager-2 manager-3 worker-1 worker-2; do
  docker rm -f -v "$n" >/dev/null 2>&1 && echo "nœud $n supprimé"
done
docker swarm leave --force 2>/dev/null && echo "swarm quitté"
true
