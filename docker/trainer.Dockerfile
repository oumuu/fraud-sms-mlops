# syntax=docker/dockerfile:1.7
# Image d'entraînement : code + données figées dans l'image => un tag = un couple (code, données).

ARG PYTHON_IMAGE=python:3.12.8-slim-bookworm

FROM ${PYTHON_IMAGE} AS data
WORKDIR /data
COPY data/ ./
RUN python download_data.py --out /data/raw

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY src/trainer/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt \
 && pip uninstall -y pip setuptools wheel \
 && find /opt/venv -name "__pycache__" -prune -exec rm -rf {} +

FROM ${PYTHON_IMAGE} AS runtime
ARG APP_VERSION=dev
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.title="fraud-sms-trainer" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}"

RUN apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip setuptools wheel \
 && groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --from=data --chown=10001:10001 /data/raw/SMSSpamCollection ./data/raw/SMSSpamCollection
COPY --from=data --chown=10001:10001 /data/sms_fr.csv ./data/sms_fr.csv
COPY --chown=10001:10001 src/trainer/fraudsms ./fraudsms

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    MLFLOW_DISABLE_AGENT_HINT=1 \
    DATA_DIR=/app/data \
    OUTPUT_DIR=/tmp/outputs \
    GIT_SHA=${GIT_SHA} \
    IMAGE_TAG=${APP_VERSION}

USER 10001:10001
HEALTHCHECK --interval=30s --timeout=5s --retries=1 CMD ["python", "-c", "import fraudsms.train"]
CMD ["python", "-m", "fraudsms.train"]
