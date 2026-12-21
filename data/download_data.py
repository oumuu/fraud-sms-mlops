"""Télécharge le jeu « SMS Spam Collection » (UCI, licence CC BY 4.0) et vérifie son empreinte.

Usage :  python data/download_data.py            (écrit data/raw/SMSSpamCollection)

L'empreinte SHA-256 est figée : si le fichier distant change, le script échoue au lieu
d'entraîner silencieusement sur d'autres données (reproductibilité).
Source : https://archive.ics.uci.edu/dataset/228/sms+spam+collection
"""
from __future__ import annotations

import argparse
import hashlib
import io
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

URL = "https://archive.ics.uci.edu/static/public/228/sms+spam+collection.zip"
MEMBER = "SMSSpamCollection"
SHA256 = "7d039a24a6083ed9ef0f806ebad56bbb976e3aeb8de05669173bfdc4996c239d"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def download(url: str, attempts: int = 5) -> bytes:
    for i in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as resp:
                return resp.read()
        except OSError as exc:
            print(f"Tentative {i}/{attempts} échouée : {exc}", file=sys.stderr)
            time.sleep(3 * i)
    raise SystemExit("Téléchargement impossible : vérifiez la connexion.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(Path(__file__).parent / "raw"))
    args = parser.parse_args()

    out_dir = Path(args.out)
    target = out_dir / MEMBER
    if target.exists() and sha256(target.read_bytes()) == SHA256:
        print(f"Déjà présent et vérifié : {target}")
        return

    print(f"Téléchargement de {URL} ...")
    archive = download(URL)
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        content = zf.read(MEMBER)

    digest = sha256(content)
    if digest != SHA256:
        raise SystemExit(f"Empreinte inattendue : {digest} (attendue {SHA256})")

    out_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    print(f"OK : {target} ({len(content.splitlines())} SMS, sha256 vérifié)")


if __name__ == "__main__":
    main()
