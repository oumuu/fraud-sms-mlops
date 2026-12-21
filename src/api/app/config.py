"""Configuration de l'API : uniquement par variables d'environnement (ConfigMap, Secret, compose)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def read_secret(file_var: str, env_var: str, default: str = "") -> str:
    """Lit un secret monté en fichier (Docker/Swarm/Kubernetes), sinon la variable d'environnement."""
    path = os.getenv(file_var)
    if path and Path(path).is_file():
        return Path(path).read_text().strip()
    return os.getenv(env_var, default)


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "oui"}


@dataclass(frozen=True)
class Settings:
    model_name: str = field(default_factory=lambda: os.getenv("MODEL_NAME", "fraud-sms"))
    model_alias: str = field(default_factory=lambda: os.getenv("MODEL_ALIAS", "champion"))
    tracking_uri: str = field(default_factory=lambda: os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5050"))
    spam_threshold: float = field(default_factory=lambda: float(os.getenv("SPAM_THRESHOLD", "0.5")))
    app_version: str = field(default_factory=lambda: os.getenv("APP_VERSION", "dev"))
    git_sha: str = field(default_factory=lambda: os.getenv("GIT_SHA", "unknown"))
    track: str = field(default_factory=lambda: os.getenv("DEPLOY_TRACK", "local"))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "local"))
    autoload: bool = field(default_factory=lambda: _bool("MODEL_AUTOLOAD", True))
    retry_seconds: float = field(default_factory=lambda: float(os.getenv("MODEL_RETRY_SECONDS", "5")))
    broken: bool = field(default_factory=lambda: _bool("BROKEN", False))
    fail_rate: float = field(default_factory=lambda: float(os.getenv("FAIL_RATE", "0")))
    admin_token: str = field(default_factory=lambda: read_secret("ADMIN_TOKEN_FILE", "ADMIN_TOKEN"))
