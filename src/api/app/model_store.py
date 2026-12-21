"""Chargement du modèle depuis le Model Registry MLflow (nom + alias fournis par configuration)."""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass

from app import metrics
from app.config import Settings

log = logging.getLogger("fraud-sms.model")


@dataclass
class ModelInfo:
    name: str
    alias: str
    version: str
    run_id: str = ""
    git_sha: str = ""
    image_tag: str = ""
    data_sha256: str = ""
    algorithm: str = ""
    f1_spam: float | None = None
    spam_ratio_train: float | None = None
    trained_at: str = ""
    loaded_at: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


class ModelStore:
    """Garde le modèle courant ; le remplacement est atomique (aucune requête sans modèle)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._model = None
        self._info: ModelInfo | None = None
        self.last_error: str = ""

    @property
    def ready(self) -> bool:
        return self._model is not None

    @property
    def info(self) -> ModelInfo | None:
        return self._info

    def get(self):
        with self._lock:
            return self._model, self._info

    def set_model(self, model, info: ModelInfo) -> None:
        """Installe un modèle (utilisé par load() et par les tests)."""
        old = self._info
        with self._lock:
            self._model, self._info = model, info
        track = self.settings.track
        if old is not None:
            metrics.MODEL_INFO.remove(old.name, old.alias, old.version, old.git_sha, track)
        metrics.MODEL_INFO.labels(info.name, info.alias, info.version, info.git_sha, track).set(1)
        metrics.MODEL_LOADED.labels(track).set(1)
        if info.spam_ratio_train is not None:
            metrics.TRAINING_SPAM_RATIO.labels(info.version, track).set(info.spam_ratio_train)
        if info.f1_spam is not None:
            metrics.TRAINING_F1.labels(info.version, track).set(info.f1_spam)

    def load(self) -> ModelInfo:
        """Résout l'alias -> version, télécharge le modèle depuis MLflow et le met en service."""
        import mlflow
        from mlflow.tracking import MlflowClient

        s = self.settings
        mlflow.set_tracking_uri(s.tracking_uri)
        client = MlflowClient()
        mv = client.get_model_version_by_alias(s.model_name, s.model_alias)
        model = mlflow.sklearn.load_model(f"models:/{s.model_name}/{mv.version}")
        model.predict_proba(["warm-up"])
        tags = mv.tags or {}

        def _float(key: str) -> float | None:
            try:
                return float(tags[key])
            except (KeyError, ValueError):
                return None

        info = ModelInfo(
            name=s.model_name, alias=s.model_alias, version=str(mv.version), run_id=mv.run_id or "",
            git_sha=tags.get("git_sha", ""), image_tag=tags.get("image_tag", ""),
            data_sha256=tags.get("data_sha256", ""), algorithm=tags.get("algorithm", ""),
            f1_spam=_float("f1_spam"), spam_ratio_train=_float("spam_ratio_train"),
            trained_at=tags.get("trained_at", ""),
            loaded_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        )
        self.set_model(model, info)
        self.last_error = ""
        log.info("Modèle chargé : %s@%s = version %s (commit %s)", info.name, info.alias, info.version,
                 info.git_sha)
        return info

    def load_forever(self, stop: threading.Event) -> None:
        """Réessaie jusqu'au succès : MLflow ou le premier modèle peuvent ne pas être encore prêts."""
        while not stop.is_set():
            try:
                self.load()
                return
            except Exception as exc:  # noqa: BLE001 - on journalise et on réessaie
                self.last_error = f"{type(exc).__name__}: {exc}"
                log.warning("Modèle pas encore disponible (%s), nouvel essai dans %ss",
                            self.last_error, self.settings.retry_seconds)
                stop.wait(self.settings.retry_seconds)
