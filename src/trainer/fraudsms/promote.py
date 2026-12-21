"""Promotion d'un modèle : déplace un alias (ex. champion) vers une version précise.

    python -m fraudsms.promote --git-sha abc1234 --to-alias champion
    python -m fraudsms.promote --from-alias challenger --to-alias champion

En production, ce script tourne dans un Job Kubernetes déclenché par Argo CD quand
le fichier values-production.yaml (dans Git) demande la promotion d'un commit donné :
Git reste ainsi la seule source de vérité, y compris pour le choix du modèle.
L'opération est idempotente : la relancer ne change rien.
"""
from __future__ import annotations

import argparse
import os
import sys

import mlflow
from mlflow.tracking import MlflowClient

from fraudsms.registry import get_version_by_alias, git_alias, wait_for_server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--git-sha", help="commit dont le modèle doit être promu")
    source.add_argument("--from-alias", help="alias source (ex. challenger)")
    parser.add_argument("--to-alias", default="champion")
    parser.add_argument("--model-name", default=os.getenv("MODEL_NAME", "fraud-sms"))
    args = parser.parse_args(argv)

    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5050")
    wait_for_server(tracking_uri)
    mlflow.set_tracking_uri(tracking_uri)
    client = MlflowClient()

    source_alias = git_alias(args.git_sha) if args.git_sha else args.from_alias
    mv = get_version_by_alias(client, args.model_name, source_alias)
    if mv is None:
        print(f"ERREUR : aucun modèle {args.model_name}@{source_alias}.", file=sys.stderr)
        return 1

    current = get_version_by_alias(client, args.model_name, args.to_alias)
    if current is not None and current.version == mv.version:
        print(f"{args.model_name}@{args.to_alias} pointe déjà sur la version {mv.version} : rien à faire.")
        return 0

    client.set_registered_model_alias(args.model_name, args.to_alias, mv.version)
    previous = current.version if current else "aucune"
    print(f"Promotion : {args.model_name}@{args.to_alias} = version {mv.version} "
          f"(avant : {previous}, commit {mv.tags.get('git_sha')}, F1 {mv.tags.get('f1_spam')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
