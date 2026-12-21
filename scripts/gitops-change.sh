#!/usr/bin/env bash
# Applique une modification GitOps (fichier values) puis la publie dans Git.
set -euo pipefail
cd "$(dirname "$0")/.."
message=$1; file=$2; shift 2
mode=${GITOPS_MODE:-pr}

python3 scripts/gitops_set.py "$file" "$@"
if git diff --quiet -- "$file"; then
  echo "Rien à changer."; exit 0
fi
[[ "$mode" == "local" ]] && exit 0

if [[ "$mode" == "push" ]]; then
  git add "$file"
  git commit -m "$message" >/dev/null
  git push
  echo "Poussé sur $(git branch --show-current) : Argo CD appliquera le changement (≈ 3 min, ou make argocd-refresh)."
else
  branch="gitops/$(date +%Y%m%d-%H%M%S)"
  git switch -c "$branch" >/dev/null
  git add "$file"
  git commit -m "$message" >/dev/null
  git push -u origin "$branch"
  gh pr create --base main --head "$branch" --title "$message" \
    --body "Modification GitOps de \`$file\` : $*. Fusionner cette PR déclenche le déploiement par Argo CD."
  git switch - >/dev/null
fi
