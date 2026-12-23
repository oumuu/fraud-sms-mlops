"""Outils communs autour du serveur MLflow et du Model Registry."""
from __future__ import annotations

import os
import time
import urllib.request

from mlflow.exceptions import MlflowException
from mlflow.tracking import MlflowClient


def git_alias(git_sha: str) -> str:
    """Alias immuable d'une version de modèle : git_<sha du commit qui l'a produite>."""
    return f"git_{git_sha}"


def aliases_for(aliases: list[str], git_sha: str, scheduled: bool) -> list[str]:
    """Alias à poser sur une nouvelle version. Un réentraînement planifié garde l'alias
    git_<commit> sur le modèle produit au déploiement de ce commit."""
    return list(aliases) if scheduled else [*aliases, git_alias(git_sha)]


def wait_for_server(tracking_uri: str, timeout: int = 300) -> None:
    """Attend que le serveur MLflow réponde (utile au démarrage d'une stack ou d'un Job)."""
    if not tracking_uri.startswith("http"):
        return
    deadline = time.time() + timeout
    url = tracking_uri.rstrip("/") + "/health"
    while True:
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status == 200:
                    return
        except OSError as exc:
            if time.time() > deadline:
                raise TimeoutError(f"MLflow injoignable sur {url} : {exc}") from exc
            print(f"En attente de MLflow ({url}) ...", flush=True)
            time.sleep(3)


def get_version_by_alias(client: MlflowClient, name: str, alias: str):
    """Renvoie la ModelVersion portant cet alias, ou None si l'alias ou le modèle n'existe pas."""
    try:
        return client.get_model_version_by_alias(name, alias)
    except MlflowException:
        return None


def env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "oui"}
