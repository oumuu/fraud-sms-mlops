"""Chargement des données : SMS Spam Collection (UCI, anglais) + corpus français du groupe."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

UCI_RELATIVE = Path("raw") / "SMSSpamCollection"
FR_RELATIVE = Path("sms_fr.csv")
LABELS = {"ham": 0, "spam": 1}


def load_uci(path: Path) -> pd.DataFrame:
    """Fichier tabulé « label<TAB>texte », une ligne par SMS."""
    df = pd.read_csv(path, sep="\t", header=None, names=["label", "text"], quoting=3, dtype=str)
    df["lang"] = "en"
    return df


def load_fr(path: Path) -> pd.DataFrame:
    """CSV « label,text » étiqueté par le groupe (SMS d'arnaque en français)."""
    df = pd.read_csv(path, dtype=str)
    df["lang"] = "fr"
    return df


def load_dataset(data_dir: str | Path) -> pd.DataFrame:
    """Renvoie un DataFrame : text, label (0 = légitime, 1 = spam), lang.

    - les libellés inconnus et les textes vides sont rejetés ;
    - les doublons exacts (même texte, même étiquette) sont supprimés : sinon un même SMS
      pourrait se retrouver à la fois dans l'entraînement et dans le test (fuite de données).
    """
    data_dir = Path(data_dir)
    frames = []
    uci = data_dir / UCI_RELATIVE
    if uci.exists():
        frames.append(load_uci(uci))
    fr = data_dir / FR_RELATIVE
    if fr.exists():
        frames.append(load_fr(fr))
    if not frames:
        raise FileNotFoundError(f"Aucune donnée trouvée dans {data_dir} (lancez data/download_data.py)")

    df = pd.concat(frames, ignore_index=True)
    df["label"] = df["label"].str.strip().str.lower()
    df["text"] = df["text"].fillna("").str.strip()
    df = df[df["label"].isin(LABELS) & (df["text"] != "")]
    df["label"] = df["label"].map(LABELS).astype(int)
    df = df.drop_duplicates(subset=["text", "label"]).reset_index(drop=True)
    return df[["text", "label", "lang"]]


def dataset_fingerprint(data_dir: str | Path) -> str:
    """Empreinte SHA-256 des fichiers de données : relie un modèle aux données exactes utilisées."""
    data_dir = Path(data_dir)
    digest = hashlib.sha256()
    for rel in (UCI_RELATIVE, FR_RELATIVE):
        path = data_dir / rel
        if path.exists():
            digest.update(str(rel).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()
