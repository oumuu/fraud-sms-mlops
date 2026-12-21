# Image « naïve » de l'API, construite UNIQUEMENT pour la comparaison du rapport (taille + Trivy).
FROM python:3.12.8-bookworm
WORKDIR /app
COPY . .
RUN pip install -r src/api/requirements.txt
ENV PYTHONPATH=/app/src/api
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
