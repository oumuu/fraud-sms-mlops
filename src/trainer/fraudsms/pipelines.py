"""Modèles candidats : TF-IDF + (Naive Bayes | régression logistique | SVM linéaire).

Chaque candidat est un Pipeline scikit-learn complet (texte brut -> probabilité de spam) :
c'est cet objet unique qui est enregistré dans MLflow puis chargé par l'API.
Les hyperparamètres se règlent par variables d'environnement (jamais en dur dans l'image).
"""
from __future__ import annotations

import os

from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC


def _env_float(name: str, default: float) -> float:
    return float(os.getenv(name, default))


def _features() -> FeatureUnion:
    """Mots (1-2 grammes) + caractères (3-5 grammes).

    Les n-grammes de caractères résistent aux fautes volontaires des fraudeurs
    (« gratuuit », « G@GNE ») et fonctionnent en anglais comme en français.
    """
    return FeatureUnion(
        [
            ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, strip_accents="unicode")),
            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True)),
        ]
    )


def build_candidates(random_state: int = 42) -> dict[str, tuple[Pipeline, dict]]:
    """Renvoie {nom: (pipeline, paramètres à journaliser)}."""
    nb_alpha = _env_float("NB_ALPHA", 0.1)
    lr_c = _env_float("LR_C", 10.0)
    svm_c = _env_float("SVM_C", 0.5)

    nb = Pipeline(
        [
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, sublinear_tf=True, strip_accents="unicode")),
            ("clf", MultinomialNB(alpha=nb_alpha)),
        ]
    )
    logreg = Pipeline(
        [
            ("features", _features()),
            ("clf", LogisticRegression(C=lr_c, class_weight="balanced", max_iter=3000,
                                       random_state=random_state)),
        ]
    )
    svm = Pipeline(
        [
            ("features", _features()),
            ("clf", CalibratedClassifierCV(LinearSVC(C=svm_c, class_weight="balanced",
                                                     random_state=random_state), cv=3)),
        ]
    )
    return {
        "tfidf_naive_bayes": (nb, {"algorithm": "MultinomialNB", "alpha": nb_alpha, "features": "word_1-2"}),
        "tfidf_logreg": (logreg, {"algorithm": "LogisticRegression", "C": lr_c,
                                  "features": "word_1-2+char_3-5", "class_weight": "balanced"}),
        "tfidf_linear_svm": (svm, {"algorithm": "LinearSVC+calibration", "C": svm_c,
                                   "features": "word_1-2+char_3-5", "class_weight": "balanced"}),
    }
