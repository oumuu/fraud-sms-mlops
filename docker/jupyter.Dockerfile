# syntax=docker/dockerfile:1.7
# JupyterLab léger pour l'exploration (mêmes bibliothèques que l'entraînement), non root.
ARG PYTHON_IMAGE=python:3.12.8-slim-bookworm

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY src/trainer/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt jupyterlab==4.7.0

FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 app \
 && useradd --uid 10001 --gid app --create-home --home-dir /home/app --shell /bin/bash app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=10001:10001 src/trainer/fraudsms /home/app/fraudsms
ENV PATH=/opt/venv/bin:$PATH PYTHONPATH=/home/app MLFLOW_DISABLE_AGENT_HINT=1
WORKDIR /home/app
USER 10001:10001
EXPOSE 8888
HEALTHCHECK --interval=15s --timeout=3s --start-period=30s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8888/api', timeout=2)"]
CMD ["sh", "-c", "exec jupyter lab --ip=0.0.0.0 --port=8888 --no-browser --ServerApp.root_dir=/home/app --IdentityProvider.token=\"$(cat ${JUPYTER_TOKEN_FILE:-/run/secrets/jupyter_token})\""]
