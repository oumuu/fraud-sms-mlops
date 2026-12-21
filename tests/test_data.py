"""Tests des données et des modèles candidats."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fraudsms.data import dataset_fingerprint, load_dataset
from fraudsms.pipelines import build_candidates

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def test_french_corpus_is_valid():
    df = pd.read_csv(DATA_DIR / "sms_fr.csv")
    assert list(df.columns) == ["label", "text"]
    assert set(df["label"]) == {"spam", "ham"}
    assert df["text"].str.strip().str.len().min() > 0
    assert len(df) >= 100


def test_load_dataset_merges_and_deduplicates(tmp_path):
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "SMSSpamCollection").write_text(
        "ham\tHello there\nspam\tWIN a prize now\nham\tHello there\nfoo\tlabel inconnu\nham\t\n"
    )
    (tmp_path / "sms_fr.csv").write_text('label,text\nspam,"Vous avez gagné 500 000 F"\nham,"Bonjour"\n')
    df = load_dataset(tmp_path)
    assert len(df) == 4
    assert set(df["label"]) == {0, 1}
    assert set(df["lang"]) == {"en", "fr"}


def test_fingerprint_changes_with_data(tmp_path):
    (tmp_path / "sms_fr.csv").write_text("label,text\nham,a\n")
    first = dataset_fingerprint(tmp_path)
    assert first == dataset_fingerprint(tmp_path)
    (tmp_path / "sms_fr.csv").write_text("label,text\nham,b\n")
    assert dataset_fingerprint(tmp_path) != first


def test_missing_data_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset(tmp_path)


@pytest.mark.parametrize("name", list(build_candidates()))
def test_candidates_fit_and_give_probabilities(name):
    pipeline, params = build_candidates()[name]
    texts = ["gagnez un iphone gratuit", "envoyez vos frais de dossier", "code secret bloqué", "free prize win",
             "on se voit demain", "merci pour hier", "je suis arrivé", "la réunion est à 10h"] * 3
    labels = [1, 1, 1, 1, 0, 0, 0, 0] * 3
    pipeline.fit(texts, labels)
    proba = pipeline.predict_proba(["vous avez gagné un iphone", "à demain"])[:, 1]
    assert proba.shape == (2,)
    assert np.all((proba >= 0) & (proba <= 1))
    assert "algorithm" in params


def test_comparison_markdown_marks_best_model():
    from fraudsms.train import comparison_markdown

    metrics = {"f1_spam": 0.9, "precision_spam": 0.95, "recall_spam": 0.85, "roc_auc": 0.99}
    results = [
        {"name": "tfidf_logreg", "metrics": {**metrics, "f1_spam": 0.80}},
        {"name": "tfidf_naive_bayes", "metrics": metrics},
    ]
    table = comparison_markdown(results, "tfidf_naive_bayes", 0.9)
    lines = [line for line in table.splitlines() if line.startswith("| TF-IDF")]
    assert lines[0].startswith("| TF-IDF + Naive Bayes | 0.9000") and lines[0].endswith("| **oui** |")
    assert "Régression logistique" in lines[1] and "**oui**" not in lines[1]
