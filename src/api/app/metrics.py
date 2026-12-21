"""Métriques Prometheus exposées sur GET /metrics."""
from prometheus_client import Counter, Gauge, Histogram

REQUESTS = Counter(
    "fraud_sms_http_requests_total", "Requêtes HTTP traitées", ["method", "route", "status", "track"]
)
LATENCY = Histogram(
    "fraud_sms_http_request_duration_seconds", "Durée des requêtes HTTP", ["route", "track"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5),
)
PREDICTIONS = Counter(
    "fraud_sms_predictions_total", "SMS classés, par classe et par version de modèle",
    ["label", "model_version", "track"],
)
SPAM_SCORE = Histogram(
    "fraud_sms_spam_probability", "Distribution des probabilités de spam", ["model_version", "track"],
    buckets=(0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 1.0),
)
MODEL_LOADED = Gauge("fraud_sms_model_loaded", "1 si un modèle est chargé et prêt", ["track"])
MODEL_INFO = Gauge(
    "fraud_sms_model_info", "Modèle servi (valeur toujours 1)",
    ["model_name", "model_alias", "model_version", "git_sha", "track"],
)
TRAINING_SPAM_RATIO = Gauge(
    "fraud_sms_training_spam_ratio", "Part de spams dans les données d'entraînement", ["model_version", "track"]
)
TRAINING_F1 = Gauge("fraud_sms_training_f1_spam", "F1 (spam) mesuré au test", ["model_version", "track"])
