# Contexte de build : racine du dépôt (voir deployer.ps1).
FROM node:22-slim AS front
WORKDIR /front
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build:cloud

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app
WORKDIR /app

COPY app/requirements.txt app/requirements-nlp.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
 && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu -r requirements-nlp.txt \
 && pip install --no-cache-dir numpy==2.2.6

COPY app/watchmybusiness ./watchmybusiness
# Tableau de bord complet, servi sous /watchy/ (la page statique reste sur /).
COPY --from=front /front/dist ./watchmybusiness/static/watchy
# Entraînement de la boucle de rétroaction (finetune léger).
COPY nlp ./nlp

RUN useradd --uid 10001 --no-create-home appli \
 && mkdir -p /tmp && chown -R appli:appli /tmp
USER appli

ENTRYPOINT ["python", "-m", "watchmybusiness"]
