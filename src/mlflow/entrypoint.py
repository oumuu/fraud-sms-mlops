"""Point d'entrée du serveur MLflow.

1. lit les identifiants dans des fichiers secrets (Compose, Swarm) ou des variables (Kubernetes) ;
2. attend PostgreSQL et MinIO, puis crée le bucket des artefacts s'il n'existe pas ;
3. remplace ce processus par `mlflow server` (exec : MLflow devient le PID 1 et reçoit les signaux).

Le mot de passe n'apparaît jamais sur la ligne de commande : il passe par MLFLOW_BACKEND_STORE_URI.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from urllib.parse import quote


def secret(name: str, default: str = "") -> str:
    path = os.getenv(f"{name}_FILE")
    if path and Path(path).is_file():
        return Path(path).read_text().strip()
    return os.getenv(name, default)


def retry(what: str, func, attempts: int = 60, delay: float = 3.0):
    for i in range(1, attempts + 1):
        try:
            return func()
        except Exception as exc:  # noqa: BLE001
            print(f"[entrypoint] {what} pas prêt ({i}/{attempts}) : {exc}", flush=True)
            time.sleep(delay)
    sys.exit(f"[entrypoint] {what} injoignable, abandon.")


def main() -> None:
    pg_host = os.getenv("POSTGRES_HOST", "postgres")
    pg_port = os.getenv("POSTGRES_PORT", "5432")
    pg_db = os.getenv("POSTGRES_DB", "mlflow")
    pg_user = os.getenv("POSTGRES_USER", "mlflow")
    pg_password = secret("POSTGRES_PASSWORD")
    bucket = os.getenv("MLFLOW_ARTIFACTS_BUCKET", "mlflow")

    os.environ["AWS_ACCESS_KEY_ID"] = secret("AWS_ACCESS_KEY_ID")
    os.environ["AWS_SECRET_ACCESS_KEY"] = secret("AWS_SECRET_ACCESS_KEY")
    os.environ.setdefault("MLFLOW_S3_ENDPOINT_URL", "http://minio:9000")

    import boto3
    import psycopg2

    retry("PostgreSQL", lambda: psycopg2.connect(host=pg_host, port=pg_port, dbname=pg_db, user=pg_user,
                                                 password=pg_password, connect_timeout=3).close())

    s3 = boto3.client("s3", endpoint_url=os.environ["MLFLOW_S3_ENDPOINT_URL"])

    def ensure_bucket():
        existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
        if bucket not in existing:
            s3.create_bucket(Bucket=bucket)
            print(f"[entrypoint] bucket '{bucket}' créé", flush=True)

    retry("MinIO", ensure_bucket)

    os.environ["MLFLOW_BACKEND_STORE_URI"] = (
        f"postgresql+psycopg2://{quote(pg_user, safe='')}:{quote(pg_password, safe='')}@{pg_host}:{pg_port}/{pg_db}"
    )
    os.environ["MLFLOW_ARTIFACTS_DESTINATION"] = f"s3://{bucket}"
    os.environ.setdefault(
        "MLFLOW_SERVER_ALLOWED_HOSTS",
        "localhost,localhost:*,127.0.0.1,127.0.0.1:*,mlflow,mlflow:*,mlflow.*,*.nip.io,*.nip.io:*",
    )
    os.environ.setdefault("MLFLOW_SERVER_ENABLE_JOB_EXECUTION", "false")
    args =["mlflow", "server", "--host", "0.0.0.0", "--port", os.getenv("MLFLOW_PORT", "5000"),
            "--serve-artifacts", "--workers", os.getenv("MLFLOW_WORKERS", "2")]
    print(f"[entrypoint] démarrage : {' '.join(args)}", flush=True)
    os.execvp(args[0], args)


if __name__ == "__main__":
    main()
