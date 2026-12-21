"""Tests unitaires de l'API (sans MLflow : le modèle est injecté)."""
from conftest import make_client


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_ready_when_model_loaded(client):
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json() == {"ready": True, "model_version": "7"}


def test_not_ready_without_model():
    with make_client() as c:
        assert c.get("/health").status_code == 200
        r = c.get("/ready")
        assert r.status_code == 503
        assert c.post("/predict", json={"text": "bonjour"}).status_code == 503


def test_predict_spam_and_ham(client):
    spam = client.post("/predict", json={"text": "gagnez 500000 F envoyez vos frais de dossier"}).json()
    ham = client.post("/predict", json={"text": "je suis bien arrivé, on se voit à 18h"}).json()
    assert spam["label"] == "spam" and spam["is_spam"] is True
    assert ham["label"] == "ham" and ham["is_spam"] is False
    assert 0 <= ham["spam_probability"] <= 1
    assert spam["model_version"] == "7" and spam["model_alias"] == "champion" and spam["track"] == "test"


def test_batch(client):
    r = client.post("/predict/batch", json={"messages": [{"text": "code secret compte bloqué"},
                                                          {"text": "merci pour hier"}]})
    assert r.status_code == 200
    assert [p["label"] for p in r.json()["predictions"]] == ["spam", "ham"]


def test_validation_rejects_empty_and_too_long(client):
    assert client.post("/predict", json={"text": ""}).status_code == 422
    assert client.post("/predict", json={"text": "a" * 1001}).status_code == 422
    assert client.post("/predict", json={}).status_code == 422


def test_model_info(client):
    body = client.get("/model-info").json()
    assert body["ready"] is True
    assert body["model"]["version"] == "7"
    assert body["model"]["git_sha"] == "abc1234"


def test_metrics_exposed(client):
    client.post("/predict", json={"text": "vous avez gagné un iphone"})
    text = client.get("/metrics").text
    for name in ("fraud_sms_http_requests_total", "fraud_sms_http_request_duration_seconds",
                 "fraud_sms_predictions_total", "fraud_sms_model_info", "fraud_sms_training_spam_ratio"):
        assert name in text
    assert 'route="/predict"' in text


def test_admin_reload_requires_token(client):
    assert client.post("/admin/reload").status_code == 403
    assert client.post("/admin/reload", headers={"Authorization": "Bearer mauvais"}).status_code == 403


def test_broken_version_fails_health(tiny_model):
    with make_client(tiny_model, broken=True) as c:
        assert c.get("/health").status_code == 503
        assert c.get("/ready").status_code == 503


def test_fail_rate_injects_errors(tiny_model):
    with make_client(tiny_model, fail_rate=1.0) as c:
        assert c.post("/predict", json={"text": "bonjour"}).status_code == 500


def test_home_page(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "SMS" in r.text
