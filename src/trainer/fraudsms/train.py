"""Entraîne les modèles candidats, journalise tout dans MLflow, applique le seuil qualité
et enregistre le meilleur modèle dans le Model Registry.

    python -m fraudsms.train

Configuration (variables d'environnement, aucune valeur en dur) :
    MLFLOW_TRACKING_URI   http://mlflow:5000 (ou file:./mlruns en CI, sans registre)
    MLFLOW_EXPERIMENT     fraud-sms
    MODEL_NAME            fraud-sms
    DATA_DIR              dossier des données (raw/SMSSpamCollection + sms_fr.csv)
    F1_THRESHOLD          F1 minimal sur la classe spam (défaut 0.90) -> sinon code retour 2
    REGISTER_MODEL        true | false
    MODEL_ALIASES         alias posés sur la nouvelle version (défaut : challenger)
    BOOTSTRAP_CHAMPION    true : pose aussi « champion » s'il n'existe encore aucun champion
    GIT_SHA, IMAGE_TAG    traçabilité (injectés à la construction de l'image)
    FORCE_TRAIN           true : ré-entraîne même si ce commit a déjà son modèle
    TRAINING_TRIGGER      deploy (défaut) ou scheduled : un réentraînement planifié repart
                          toujours de zéro et ne déplace pas l'alias git_<commit>
    OUTPUT_DIR            où écrire metrics.json
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import mlflow
import numpy as np
from mlflow.models import infer_signature
from mlflow.tracking import MlflowClient
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

from fraudsms.data import dataset_fingerprint, load_dataset
from fraudsms.pipelines import build_candidates
from fraudsms.registry import aliases_for, env_bool, get_version_by_alias, git_alias, wait_for_server

EXIT_GATE_FAILED = 2
COMPARED_METRICS = ("f1_spam", "precision_spam", "recall_spam", "roc_auc")
LABELS = {
    "tfidf_naive_bayes": "TF-IDF + Naive Bayes",
    "tfidf_logreg": "TF-IDF + Régression logistique",
    "tfidf_linear_svm": "TF-IDF + SVM linéaire",
}
EXPERIMENT_NOTE = """\
**Détection de SMS frauduleux** : chaque exécution `entrainement-<commit>` compare 3 modèles.

- Cliquez sur **+** à gauche d'une exécution pour afficher les 3 modèles candidats.
- Ouvrez l'exécution parente : sa description contient le **tableau comparatif**.
- Pour des graphiques, cochez les 3 modèles puis cliquez sur **Compare**.

Seul le meilleur (F1 sur la classe spam) est enregistré dans **Models → fraud-sms**.
"""


def evaluate(model, x_test, y_test, lang_test) -> dict[str, float]:
    t0 = time.perf_counter()
    proba = model.predict_proba(x_test)[:, 1]
    predict_ms = (time.perf_counter() - t0) * 1000 / len(x_test)
    pred = (proba >= 0.5).astype(int)
    metrics = {
        "precision_spam": precision_score(y_test, pred),
        "recall_spam": recall_score(y_test, pred),
        "f1_spam": f1_score(y_test, pred),
        "accuracy": accuracy_score(y_test, pred),
        "roc_auc": roc_auc_score(y_test, proba),
        "predict_ms_per_sms": predict_ms,
    }
    fr = lang_test == "fr"
    if fr.sum() and len(set(y_test[fr])) == 2:
        metrics["f1_spam_fr"] = f1_score(y_test[fr], pred[fr])
    return {k: round(float(v), 4) for k, v in metrics.items()}


def comparison_markdown(results: list[dict], best_name: str, threshold: float) -> str:
    """Tableau comparatif des candidats (affiché comme description du run parent dans MLflow)."""
    lines = [
        "### Comparaison des modèles (jeu de test)",
        "",
        "| Modèle | F1 spam | Précision | Rappel | ROC AUC | Retenu |",
        "|---|---|---|---|---|---|",
    ]
    for r in sorted(results, key=lambda r: -r["metrics"]["f1_spam"]):
        m = r["metrics"]
        mark = "**oui**" if r["name"] == best_name else ""
        lines.append(f"| {LABELS.get(r['name'], r['name'])} | {m['f1_spam']:.4f} | {m['precision_spam']:.4f} "
                     f"| {m['recall_spam']:.4f} | {m['roc_auc']:.4f} | {mark} |")
    lines += ["", f"Critère : meilleur F1 sur la classe spam, seuil qualité {threshold:.2f}."]
    return "\n".join(lines)


def ensure_aliases(client: MlflowClient, name: str, version: str, aliases: list[str]) -> None:
    for alias in aliases:
        client.set_registered_model_alias(name, alias, version)
        print(f"  alias {name}@{alias} -> version {version}", flush=True)


def main() -> int:
    tracking_uri = os.getenv("MLFLOW_TRACKING_URI", "file:./mlruns")
    experiment = os.getenv("MLFLOW_EXPERIMENT", "fraud-sms")
    model_name = os.getenv("MODEL_NAME", "fraud-sms")
    data_dir = Path(os.getenv("DATA_DIR") or Path(__file__).resolve().parents[3] / "data")
    threshold = float(os.getenv("F1_THRESHOLD", "0.90"))
    register = env_bool("REGISTER_MODEL", True)
    aliases = [a.strip() for a in os.getenv("MODEL_ALIASES", "challenger").split(",") if a.strip()]
    bootstrap_champion = env_bool("BOOTSTRAP_CHAMPION", True)
    git_sha = os.getenv("GIT_SHA", "local")
    image_tag = os.getenv("IMAGE_TAG", "local")
    trigger = os.getenv("TRAINING_TRIGGER", "deploy")
    scheduled = trigger == "scheduled"
    force = env_bool("FORCE_TRAIN", False) or scheduled
    test_size = float(os.getenv("TEST_SIZE", "0.2"))
    seed = int(os.getenv("RANDOM_STATE", "42"))
    out_dir = Path(os.getenv("OUTPUT_DIR", "outputs"))

    if tracking_uri.startswith("file:"):
        os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    wait_for_server(tracking_uri)
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment(experiment)
    mlflow.set_experiment_tags({"mlflow.experimentKind": "custom_model_development",
                                "mlflow.note.content": EXPERIMENT_NOTE})
    client = MlflowClient()

    fingerprint = dataset_fingerprint(data_dir)
    all_aliases = aliases_for(aliases, git_sha, scheduled)

    if register and not force:
        existing = get_version_by_alias(client, model_name, git_alias(git_sha))
        if existing and existing.tags.get("data_sha256") == fingerprint:
            print(f"Modèle déjà enregistré pour le commit {git_sha} (version {existing.version}) : "
                  "pas de ré-entraînement.", flush=True)
            ensure_aliases(client, model_name, existing.version, all_aliases)
            return 0

    df = load_dataset(data_dir)
    x, y, lang = df["text"].to_numpy(), df["label"].to_numpy(), df["lang"].to_numpy()
    x_train, x_test, y_train, y_test, _, lang_test = train_test_split(
        x, y, lang, test_size=test_size, stratify=y, random_state=seed
    )
    spam_ratio = float(y_train.mean())
    print(f"Données : {len(df)} SMS ({int(y.sum())} spams, {int((lang == 'fr').sum())} en français) "
          f"- entraînement {len(x_train)} / test {len(x_test)}", flush=True)

    results = []
    run_name = (f"reentrainement-planifie-{datetime.now(UTC):%Y-%m-%d}" if scheduled
                else f"entrainement-{git_sha}")
    with mlflow.start_run(run_name=run_name) as parent:
        mlflow.set_tags({"git_sha": git_sha, "image_tag": image_tag, "data_sha256": fingerprint,
                         "role": "parent", "trigger": trigger})
        mlflow.log_params({"n_samples": len(df), "n_train": len(x_train), "n_test": len(x_test),
                           "test_size": test_size, "random_state": seed, "f1_threshold": threshold})
        mlflow.log_metric("spam_ratio_train", round(spam_ratio, 4))

        for name, (pipeline, params) in build_candidates(seed).items():
            with mlflow.start_run(run_name=name, nested=True) as child:
                t0 = time.perf_counter()
                pipeline.fit(x_train, y_train)
                fit_s = time.perf_counter() - t0
                metrics = evaluate(pipeline, x_test, y_test, lang_test)
                metrics["fit_seconds"] = round(fit_s, 2)
                mlflow.set_tags({"git_sha": git_sha, "candidate": name, "data_sha256": fingerprint})
                mlflow.log_params(params)
                mlflow.log_metrics({**metrics, "spam_ratio_train": round(spam_ratio, 4)})
                pred = (pipeline.predict_proba(x_test)[:, 1] >= 0.5).astype(int)
                mlflow.log_dict({"labels": ["ham", "spam"],
                                 "matrix": confusion_matrix(y_test, pred).tolist()}, "confusion_matrix.json")
                mlflow.log_text(classification_report(y_test, pred, target_names=["ham", "spam"]),
                                "classification_report.txt")
                results.append({"name": name, "run_id": child.info.run_id, "params": params,
                                "metrics": metrics, "pipeline": pipeline})
                print(f"  {name:<20} F1 spam={metrics['f1_spam']:.4f}  précision={metrics['precision_spam']:.4f}"
                      f"  rappel={metrics['recall_spam']:.4f}  ({fit_s:.1f}s)", flush=True)

        best = max(results, key=lambda r: (r["metrics"]["f1_spam"], r["metrics"]["precision_spam"]))
        best_f1 = best["metrics"]["f1_spam"]
        passed = best_f1 >= threshold
        mlflow.set_tags({"best_candidate": best["name"], "quality_gate": "passed" if passed else "failed"})
        mlflow.log_metric("best_f1_spam", best_f1)

        table = comparison_markdown(results, best["name"], threshold)
        mlflow.set_tag("mlflow.note.content", table)
        mlflow.log_text(table, "comparaison_modeles.md")
        mlflow.log_dict({r["name"]: r["metrics"] for r in results}, "comparaison_modeles.json")
        mlflow.log_metrics({f"{r['name']}.{k}": r["metrics"][k]
                            for r in results for k in COMPARED_METRICS})
        for r in results:
            client.set_tag(r["run_id"], "retenu", "oui" if r is best else "non")

        summary = {
            "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_sha": git_sha, "image_tag": image_tag, "data_sha256": fingerprint,
            "best": best["name"], "best_f1_spam": best_f1, "f1_threshold": threshold,
            "quality_gate": "passed" if passed else "failed", "spam_ratio_train": round(spam_ratio, 4),
            "candidates": {r["name"]: r["metrics"] for r in results},
            "parent_run_id": parent.info.run_id, "model_version": None,
        }

        if not passed:
            print(f"ÉCHEC du seuil qualité : F1 spam {best_f1:.4f} < {threshold}. Aucun modèle enregistré.",
                  flush=True)
        else:
            with mlflow.start_run(run_id=best["run_id"], nested=True):
                example = np.array(["Félicitations, vous avez gagné 500 000 F !", "On se voit à 18h ?"])
                signature = infer_signature(example, best["pipeline"].predict_proba(example)[:, 1])
                model_info = mlflow.sklearn.log_model(
                    best["pipeline"], name="model", signature=signature, input_example=example,
                    serialization_format=os.getenv("SERIALIZATION_FORMAT", "skops"),
                )
            if register:
                mv = mlflow.register_model(model_info.model_uri, model_name)
                version_tags = {
                    "git_sha": git_sha, "image_tag": image_tag, "data_sha256": fingerprint,
                    "run_id": best["run_id"], "candidate": best["name"],
                    "algorithm": best["params"]["algorithm"], "f1_spam": str(best_f1),
                    "spam_ratio_train": str(round(spam_ratio, 4)), "trained_at": summary["trained_at"],
                    "trigger": trigger,
                }
                for key, value in version_tags.items():
                    client.set_model_version_tag(model_name, mv.version, key, value)
                to_set = list(all_aliases)
                if bootstrap_champion and get_version_by_alias(client, model_name, "champion") is None:
                    to_set.append("champion")
                ensure_aliases(client, model_name, mv.version, to_set)
                summary["model_version"] = mv.version
                print(f"Modèle enregistré : {model_name} version {mv.version} ({best['name']}, F1={best_f1:.4f})",
                      flush=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"Résumé écrit dans {out_dir / 'metrics.json'}", flush=True)
    return 0 if passed else EXIT_GATE_FAILED


if __name__ == "__main__":
    sys.exit(main())
