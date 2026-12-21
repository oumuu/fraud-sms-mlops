# syntax=docker/dockerfile:1.7
# Serveur MLflow (tracking + Model Registry) : métadonnées dans PostgreSQL, artefacts dans MinIO.

ARG PYTHON_IMAGE=python:3.12.8-slim-bookworm

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY src/mlflow/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
 && pip uninstall -y pip wheel \
 && find /opt/venv -name "__pycache__" -prune -exec rm -rf {} +

FROM ${PYTHON_IMAGE} AS runtime
LABEL org.opencontainers.image.title="fraud-sms-mlflow" \
      org.opencontainers.image.version="3.18.2"
RUN apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip setuptools wheel \
 && groupadd --gid 10001 mlflow \
 && useradd --uid 10001 --gid mlflow --no-create-home --shell /usr/sbin/nologin mlflow

COPY --from=builder /opt/venv /opt/venv
COPY --chown=10001:10001 src/mlflow/entrypoint.py /app/entrypoint.py
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    MLFLOW_DISABLE_AGENT_HINT=1
USER 10001:10001
EXPOSE 5000
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=2)"]
ENTRYPOINT ["python", "/app/entrypoint.py"]
