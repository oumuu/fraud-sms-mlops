"""Test de qualité : le meilleur modèle doit dépasser le seuil de F1 sur les vraies données.

Lancé en CI par le job « model-quality » (python -m fraudsms.train fait la même vérification
et fait échouer le pipeline si le seuil n'est pas atteint).
"""
import os
from pathlib import Path

import pytest
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split

from fraudsms.data import load_dataset
from fraudsms.pipelines import build_candidates

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
THRESHOLD = float(os.getenv("F1_THRESHOLD", "0.90"))


@pytest.mark.quality
@pytest.mark.skipif(not (DATA_DIR / "raw" / "SMSSpamCollection").exists(),
                    reason="données UCI absentes (python data/download_data.py)")
def test_best_model_beats_threshold():
    df = load_dataset(DATA_DIR)
    x_tr, x_te, y_tr, y_te = train_test_split(df["text"], df["label"], test_size=0.2,
                                              stratify=df["label"], random_state=42)
    scores = {}
    for name, (pipeline, _) in build_candidates().items():
        pipeline.fit(x_tr, y_tr)
        scores[name] = f1_score(y_te, pipeline.predict(x_te))
    assert max(scores.values()) >= THRESHOLD, scores
