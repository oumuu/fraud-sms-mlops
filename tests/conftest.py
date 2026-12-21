"""Fixtures : un petit modèle entraîné en mémoire remplace MLflow pendant les tests de l'API."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline

from app.config import Settings
from app.main import create_app
from app.model_store import ModelInfo, ModelStore

SPAM = ["gagnez 500000 F envoyez vos frais", "vous avez gagné un iphone cliquez", "code secret compte bloqué",
        "WINNER free prize call now", "urgent envoyez 5000 F frais de dossier"]
HAM = ["on se voit à 18h", "je suis bien arrivé maman", "la réunion est reportée", "merci pour hier soir",
       "tu viens manger ce midi"]


@pytest.fixture(scope="session")
def tiny_model():
    model = Pipeline([("tfidf", TfidfVectorizer()), ("clf", MultinomialNB())])
    model.fit(SPAM + HAM, [1] * len(SPAM) + [0] * len(HAM))
    return model


def make_client(tiny_model=None, **overrides) -> TestClient:
    settings = Settings(autoload=False, track="test", admin_token="s3cret", **overrides)
    store = ModelStore(settings)
    if tiny_model is not None:
        store.set_model(tiny_model, ModelInfo(name="fraud-sms", alias="champion", version="7", git_sha="abc1234",
                                              f1_spam=0.97, spam_ratio_train=0.13))
    return TestClient(create_app(settings, store))


@pytest.fixture
def client(tiny_model):
    with make_client(tiny_model) as c:
        yield c
