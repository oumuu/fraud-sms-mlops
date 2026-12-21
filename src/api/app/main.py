"""API FastAPI : détection de SMS frauduleux.

Routes :
    POST /predict         un SMS  -> spam / ham + probabilité
    POST /predict/batch   jusqu'à 100 SMS
    GET  /health          vivacité (liveness) : le processus répond
    GET  /ready           disponibilité (readiness) : le modèle est chargé
    GET  /model-info      quel modèle est servi (version, commit, données, F1)
    GET  /metrics         métriques au format Prometheus
    POST /admin/reload    recharge le modèle de l'alias (jeton administrateur requis)
    GET  /                petite page de test
"""
from __future__ import annotations

import hmac
import logging
import random
import socket
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app import metrics
from app.config import Settings
from app.model_store import ModelStore
from app.schemas import BatchIn, BatchOut, PredictionOut, SMSIn

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("fraud-sms.api")

STATIC_DIR = Path(__file__).parent / "static"
SERVED_BY = socket.gethostname()


def create_app(settings: Settings | None = None, store: ModelStore | None = None) -> FastAPI:
    settings = settings or Settings()
    store = store or ModelStore(settings)
    stop = threading.Event()
    metrics.MODEL_LOADED.labels(settings.track).set(0)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.autoload:
            threading.Thread(target=store.load_forever, args=(stop,), daemon=True).start()
        if settings.broken:
            log.warning("BROKEN=1 : version volontairement défectueuse (/health renvoie 503)")
        yield
        stop.set()

    app = FastAPI(title="Fraud SMS API", version=settings.app_version, lifespan=lifespan)
    app.state.settings = settings
    app.state.store = store

    @app.middleware("http")
    async def observe(request: Request, call_next):
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = route.path if route is not None else "other"
            metrics.REQUESTS.labels(request.method, path, str(status), settings.track).inc()
            metrics.LATENCY.labels(path, settings.track).observe(time.perf_counter() - start)

    def _classify(texts: list[str]) -> list[PredictionOut]:
        model, info = store.get()
        if model is None:
            raise HTTPException(status_code=503, detail="Modèle pas encore chargé")
        if settings.fail_rate and random.random() < settings.fail_rate:
            raise HTTPException(status_code=500, detail="Erreur simulée (FAIL_RATE)")
        start = time.perf_counter()
        probas = model.predict_proba(texts)[:, 1]
        latency_ms = (time.perf_counter() - start) * 1000 / len(texts)
        out = []
        for p in probas:
            is_spam = bool(p >= settings.spam_threshold)
            label = "spam" if is_spam else "ham"
            metrics.PREDICTIONS.labels(label, info.version, settings.track).inc()
            metrics.SPAM_SCORE.labels(info.version, settings.track).observe(float(p))
            out.append(PredictionOut(
                label=label, is_spam=is_spam, spam_probability=round(float(p), 4),
                threshold=settings.spam_threshold, model_name=info.name, model_alias=info.alias,
                model_version=info.version, track=settings.track, served_by=SERVED_BY,
                latency_ms=round(latency_ms, 3),
            ))
        return out

    @app.post("/predict", response_model=PredictionOut)
    def predict(sms: SMSIn) -> PredictionOut:
        return _classify([sms.text])[0]

    @app.post("/predict/batch", response_model=BatchOut)
    def predict_batch(batch: BatchIn) -> BatchOut:
        return BatchOut(predictions=_classify([m.text for m in batch.messages]))

    @app.get("/health")
    def health():
        if settings.broken:
            raise HTTPException(status_code=503, detail=f"version {settings.app_version} défectueuse")
        return {"status": "ok", "version": settings.app_version, "served_by": SERVED_BY}

    @app.get("/ready")
    def ready(response: Response):
        if settings.broken or not store.ready:
            response.status_code = 503
            return {"ready": False, "reason": "défectueuse" if settings.broken else "modèle en chargement",
                    "last_error": store.last_error}
        return {"ready": True, "model_version": store.info.version}

    @app.get("/model-info")
    def model_info():
        info = store.info
        return {
            "app": {"version": settings.app_version, "git_sha": settings.git_sha, "track": settings.track,
                    "environment": settings.environment, "served_by": SERVED_BY},
            "model": info.as_dict() if info else None,
            "ready": store.ready,
            "spam_threshold": settings.spam_threshold,
            "tracking_uri": settings.tracking_uri,
        }

    @app.get("/metrics")
    def prometheus_metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/admin/reload")
    def reload_model(authorization: str = Header(default="")):
        expected = settings.admin_token
        given = authorization.removeprefix("Bearer ").strip()
        if not expected or not hmac.compare_digest(given, expected):
            raise HTTPException(status_code=403, detail="Jeton administrateur invalide")
        try:
            info = store.load()
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=f"Rechargement impossible : {exc}") from exc
        return {"reloaded": True, "model": info.as_dict()}

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
