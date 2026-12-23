# Plateforme MLOps « fraud-sms » — toutes les commandes du projet.

SHELL := /bin/bash
.DEFAULT_GOAL := help

VERSION          := $(shell cat VERSION)
GIT_SHA          := $(shell git rev-parse --short=7 HEAD 2>/dev/null || echo local)
APP_TAG          ?= $(VERSION)-$(GIT_SHA)
REGISTRY         ?= localhost:5001
MLFLOW_IMAGE_TAG ?= 3.18.2-1
PYTHON           ?= python3
K8S_PREFIX       := $(shell grep -m1 'repository: ghcr.io' helm/fraud-sms/values.yaml | awk '{print $$2}' | sed 's|/fraud-sms-api||')
STAGING_VALUES   := helm/fraud-sms/values-staging.yaml
PROD_VALUES      := helm/fraud-sms/values-production.yaml
GITOPS_MODE      ?= pr
ARGOCD_VERSION   ?= v3.6.7
KPS_VERSION      ?= 96.9.1
INGRESS_NGINX_VERSION ?= 4.15.1

export APP_TAG GIT_SHA REGISTRY MLFLOW_IMAGE_TAG GITOPS_MODE

.PHONY: help
help: ## Affiche cette aide
	@awk 'BEGIN{FS=":.*## "} /^##@/{printf "\n\033[1m%s\033[0m\n", substr($$0,5)} /^[a-zA-Z0-9_-]+:.*## /{printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo; echo "  APP_TAG=$(APP_TAG)  REGISTRY=$(REGISTRY)  K8S_PREFIX=$(K8S_PREFIX)"

##@ Préparation
.PHONY: secrets data venv test lint set-repo
secrets: ## Génère les secrets locaux dans secrets/ (jamais commités)
	@./scripts/gen-secrets.sh

data: ## Télécharge et vérifie le jeu SMS Spam Collection (UCI)
	@$(PYTHON) data/download_data.py

venv: ## Crée .venv avec les dépendances de développement
	$(PYTHON) -m venv .venv && .venv/bin/pip install -q -r requirements-dev.txt
	@echo "Activez-le : source .venv/bin/activate"

test: ## Tests unitaires + test de qualité du modèle
	$(PYTHON) -m pytest -q

lint: ## Analyse statique du code (ruff)
	$(PYTHON) -m ruff check src tests scripts data

set-repo: ## Change le compte GitHub des fichiers de déploiement, pour un fork (make set-repo GITHUB_OWNER=moncompte)
	@./scripts/set-repo.sh $(GITHUB_OWNER)

##@ Phase A/B — Images et Compose
.PHONY: build up down ps logs clean sizes trivy push backup restore demo-persistence
build: data secrets ## Construit les images (api, trainer, mlflow, jupyter)
	docker compose build

up: data secrets ## Lance toute la plateforme (docker compose up -d)
	docker compose up -d --build
	@echo; echo "API    : http://localhost:8000"; echo "MLflow : http://localhost:5050"
	@echo "Jupyter: http://127.0.0.1:8888 (jeton : secrets/jupyter_token.txt)"

down: ## Arrête la plateforme (volumes conservés)
	docker compose down

ps: ## État des conteneurs
	docker compose ps -a

logs: ## Journaux (make logs S=api)
	docker compose logs -f --tail=100 $(S)

clean: ## Arrête ET supprime les volumes (perte des données !)
	docker compose down -v

sizes: ## Compare la taille image naïve / image optimisée
	@./scripts/compare-sizes.sh

trivy: ## Rapports Trivy avant/après dans security/trivy/reports
	@./security/trivy/scan.sh

push: ## Pousse les images dans le registre local (registry:2)
	docker compose up -d registry
	docker compose push mlflow trainer api

backup: ## Sauvegarde : pg_dump + archives tar des volumes
	@./scripts/backup.sh

restore: ## Restauration (make restore BACKUP=backups/<horodatage>)
	@./scripts/restore.sh $(BACKUP)

demo-persistence: ## Démo : le modèle survit à docker compose down/up
	@./scripts/demo-persistence.sh

##@ Phase C — Docker Swarm (3 managers + 2 workers)
.PHONY: swarm-up swarm-registry swarm-push swarm-secrets swarm-deploy swarm-status swarm-drain swarm-undrain swarm-rollback-demo swarm-rm swarm-down
swarm-up: ## Crée le cluster (docker-desktop + 4 nœuds dind)
	docker compose down
	@./swarm/cluster-up.sh

swarm-registry: ## Registre du cluster (service Swarm sur le port 5001)
	@./swarm/registry.sh

swarm-push: ## Construit et pousse les images dans le registre du cluster
	docker compose build mlflow trainer api
	docker compose push mlflow trainer api

swarm-secrets: secrets ## Crée les secrets Swarm
	@./swarm/create-secrets.sh

swarm-deploy: ## Déploie la stack « fraud »
	docker stack deploy --detach=true -c swarm/stack.yml fraud
	@echo "Suivre : make swarm-status   |   API : http://localhost:8000   MLflow : http://localhost:5050"

swarm-status: ## Nœuds, services et placement des réplicas de l'API
	@docker node ls; echo; docker stack services fraud; echo; docker service ps fraud_api --filter desired-state=running

swarm-drain: ## Vide un worker (make swarm-drain NODE=worker-1)
	docker node update --availability drain $(or $(NODE),worker-1)
	@sleep 15; docker service ps fraud_api --filter desired-state=running

swarm-undrain: ## Remet le worker en service et rééquilibre
	docker node update --availability active $(or $(NODE),worker-1)
	docker service update --force --detach=false fraud_api

swarm-rollback-demo: ## Publie une version défectueuse (BROKEN=1) -> rollback automatique
	-docker service update --env-add BROKEN=1 --detach=false fraud_api
	@docker service inspect fraud_api --format 'État : {{.UpdateStatus.State}} — {{.UpdateStatus.Message}}'
	@printf 'BROKEN encore présent ? '; docker service inspect fraud_api --format '{{range .Spec.TaskTemplate.ContainerSpec.Env}}{{.}} {{end}}' | grep -q 'BROKEN=1' && echo "oui" || echo "non : version précédente restaurée"

swarm-rm: ## Supprime la stack
	docker stack rm fraud

swarm-down: ## Démonte tout le cluster
	@./swarm/cluster-down.sh

##@ Phase D — Kubernetes (k3d), Helm, Argo CD
.PHONY: k8s-up k8s-down k8s-namespaces k8s-secrets k8s-images k8s-platform k8s-local helm-lint monitoring-install argocd-install argocd-password argocd-apps argocd-refresh tunnel rbac rbac-check selfheal-demo
k8s-up: ## Démarre le cluster k3d « fraud » + ingress-nginx
	k3d cluster create fraud --servers 1 --agents 0 --k3s-arg "--disable=traefik@server:0" \
	  -p "80:80@loadbalancer" --wait
	helm repo add ingress-nginx https://kubernetes.github.io/ingress-nginx >/dev/null 2>&1 || true
	helm repo update ingress-nginx
	helm upgrade --install ingress-nginx ingress-nginx/ingress-nginx --version $(INGRESS_NGINX_VERSION) \
	  -n ingress-nginx --create-namespace --set controller.admissionWebhooks.enabled=false \
	  --set controller.resources.requests.memory=90Mi --set controller.resources.limits.memory=256Mi \
	  --wait --timeout 10m
	kubectl get nodes

k8s-down: ## Supprime le cluster k3d (libère la RAM ; à refaire avec make k8s-up)
	k3d cluster delete fraud

k8s-namespaces: ## Namespaces (avec Pod Security restricted sur staging/production)
	kubectl apply -f k8s/cluster/namespaces.yaml

k8s-secrets: k8s-namespaces secrets ## Secrets Kubernetes créés hors de Git
	@./k8s/create-secrets.sh

k8s-images: ## Copie les images locales dans le cluster k3d (sans passer par un registre)
	docker compose build mlflow trainer api
	docker tag $(REGISTRY)/fraud-sms-api:$(APP_TAG)     $(K8S_PREFIX)/fraud-sms-api:$(APP_TAG)
	docker tag $(REGISTRY)/fraud-sms-trainer:$(APP_TAG) $(K8S_PREFIX)/fraud-sms-trainer:$(APP_TAG)
	docker tag $(REGISTRY)/fraud-sms-mlflow:$(MLFLOW_IMAGE_TAG) $(K8S_PREFIX)/fraud-sms-mlflow:$(MLFLOW_IMAGE_TAG)
	k3d image import -c fraud $(K8S_PREFIX)/fraud-sms-api:$(APP_TAG) \
	  $(K8S_PREFIX)/fraud-sms-trainer:$(APP_TAG) $(K8S_PREFIX)/fraud-sms-mlflow:$(MLFLOW_IMAGE_TAG)

k8s-platform: k8s-secrets ## MLflow + PostgreSQL + MinIO (sans Argo CD)
	kubectl apply -f k8s/platform/
	kubectl -n mlops rollout status statefulset/postgres --timeout=300s
	kubectl -n mlops rollout status deploy/minio --timeout=300s
	kubectl -n mlops rollout status deploy/mlflow --timeout=600s

k8s-local: k8s-platform ## Déploie staging + production avec Helm directement (sans Argo CD)
	helm upgrade --install fraud-sms-staging helm/fraud-sms -n staging \
	  -f helm/fraud-sms/values-staging.yaml --set stable.image.tag=$(APP_TAG) --set training.image.tag=$(APP_TAG) --wait --timeout 15m
	helm upgrade --install fraud-sms-production helm/fraud-sms -n production \
	  -f helm/fraud-sms/values-production.yaml --set stable.image.tag=$(APP_TAG) --wait --timeout 10m
	kubectl get pods -n staging; kubectl get pods -n production

helm-lint: ## Vérifie le chart (lint + rendu des deux environnements)
	helm lint helm/fraud-sms -f helm/fraud-sms/values-staging.yaml
	helm lint helm/fraud-sms -f helm/fraud-sms/values-production.yaml
	helm template t helm/fraud-sms -f helm/fraud-sms/values-production.yaml \
	  --set canary.enabled=true --set canary.modelAlias=git_abc1234 --set modelPromotion.gitSha=abc1234 > /dev/null
	@echo "Chart OK"

monitoring-install: k8s-secrets ## Prometheus + Grafana + Alertmanager (kube-prometheus-stack)
	helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
	helm repo update prometheus-community
	helm upgrade --install kps prometheus-community/kube-prometheus-stack --version $(KPS_VERSION) \
	  -n monitoring -f monitoring/kube-prometheus-stack.values.yaml --wait --timeout 15m
	kubectl apply -k monitoring/

argocd-install: ## Installe Argo CD
	kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
	kubectl apply -n argocd --server-side --force-conflicts \
	  -f https://raw.githubusercontent.com/argoproj/argo-cd/$(ARGOCD_VERSION)/manifests/install.yaml
	kubectl -n argocd rollout status deploy/argocd-server --timeout=600s

argocd-password: ## Mot de passe admin initial d'Argo CD
	@kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
	@echo "Interface : kubectl -n argocd port-forward svc/argocd-server 8080:443  ->  https://localhost:8080"

argocd-apps: ## Déclare le projet et les applications (platform, monitoring, staging, production)
	kubectl apply -f k8s/argocd/project.yaml
	kubectl apply -f k8s/argocd/applications.yaml
	kubectl -n argocd get applications

argocd-refresh: ## Force Argo CD à relire Git tout de suite (au lieu d'attendre ≈ 3 min)
	@for app in platform monitoring-config fraud-sms-staging fraud-sms-production; do \
	  kubectl -n argocd annotate application $$app argocd.argoproj.io/refresh=normal --overwrite >/dev/null; done
	kubectl -n argocd get applications

tunnel: ## (inutile avec k3d : le port 80 du Mac est déjà relié à l'Ingress)
	@echo "Avec k3d, le port 80 est déjà publié : ouvrez directement http://fraud-sms.127.0.0.1.nip.io"

rbac: ## Rôle lecture seule « data-scientist » sur production
	kubectl apply -f security/rbac/data-scientist.yaml

rbac-check: ## Vérifie le RBAC (utilisateur data-scientist et ServiceAccount de l'API)
	@for c in "list pods" "get pods/log" "delete pods" "get secrets" "patch deployments"; do \
	  printf "  data-scientist peut-il %-18s dans production ? " "$$c"; kubectl auth can-i $$c -n production --as data-scientist || true; done
	@printf "  data-scientist peut-il list pods dans staging ? "; kubectl auth can-i list pods -n staging --as data-scientist || true
	@printf "  ServiceAccount de l'API peut-il list pods ? "; kubectl auth can-i list pods -n production --as system:serviceaccount:production:fraud-sms || true

selfheal-demo: ## Supprime le Deployment de production à la main : Argo CD le recrée
	kubectl -n production delete deployment fraud-sms-stable
	@echo "Supprimé. Argo CD (selfHeal) le recrée :"; sleep 20; kubectl -n production get deploy

##@ Phase E — CI/CD, rolling update, canary
.PHONY: gitops-staging prod-init canary-start canary-start-faulty canary-50 canary-promote canary-abort canary-analysis rollback-git loadtest loadtest-k8s hpa-watch trace retrain-now retrain-status
gitops-staging: ## (sans CI) Déploie APP_TAG en staging via Git
	@GITOPS_MODE=push ./scripts/gitops-change.sh "chore(staging): déploie $(APP_TAG)" $(STAGING_VALUES) \
	  staging.api.tag=$(APP_TAG) staging.trainer.tag=$(APP_TAG)

prod-init: ## Premier déploiement : la production prend la version validée en staging (PR)
	@TAG=$$($(PYTHON) scripts/gitops_set.py $(STAGING_VALUES) --get staging.api.tag); \
	./scripts/gitops-change.sh "feat(prod): initialisation avec $$TAG" $(PROD_VALUES) production.stable.tag=$$TAG

canary-start: ## Canary en production : version de staging à 10 % du trafic
	@TAG=$$($(PYTHON) scripts/gitops_set.py $(STAGING_VALUES) --get staging.api.tag); SHA=$${TAG##*-}; \
	./scripts/gitops-change.sh "feat(prod): canary $$TAG à 10 %" $(PROD_VALUES) production.canary.enabled=true \
	  production.canary.tag=$$TAG production.canary.alias=git_$$SHA production.canary.weight=10 production.canary.failrate=0

canary-start-faulty: ## Canary volontairement défaillant (30 % d'erreurs) pour démontrer l'abandon
	@TAG=$$($(PYTHON) scripts/gitops_set.py $(STAGING_VALUES) --get staging.api.tag); SHA=$${TAG##*-}; \
	./scripts/gitops-change.sh "test(prod): canary défaillant $$TAG" $(PROD_VALUES) production.canary.enabled=true \
	  production.canary.tag=$$TAG production.canary.alias=git_$$SHA production.canary.weight=50 production.canary.failrate=0.3

canary-50: ## Passe le canary à 50 % du trafic
	@./scripts/gitops-change.sh "feat(prod): canary à 50 %" $(PROD_VALUES) production.canary.weight=50

canary-promote: ## Généralise le canary : nouvelle image stable + modèle promu champion
	@TAG=$$($(PYTHON) scripts/gitops_set.py $(PROD_VALUES) --get production.canary.tag); SHA=$${TAG##*-}; \
	./scripts/gitops-change.sh "feat(prod): promotion de $$TAG (modèle git_$$SHA -> champion)" $(PROD_VALUES) \
	  production.stable.tag=$$TAG production.promotion.gitsha=$$SHA production.canary.enabled=false \
	  production.canary.weight=10 production.canary.failrate=0

canary-abort: ## Abandonne le canary : 100 % du trafic revient à la version stable
	@GITOPS_MODE=$${GITOPS_MODE:-push} ./scripts/gitops-change.sh "revert(prod): abandon du canary" $(PROD_VALUES) \
	  production.canary.enabled=false production.canary.failrate=0

canary-analysis: ## Verdict PROMOUVOIR / ABANDONNER à partir des métriques Prometheus
	@$(PYTHON) scripts/canary_analysis.py --prometheus http://prometheus.127.0.0.1.nip.io --namespace production

rollback-git: ## Retour arrière GitOps : annule le dernier commit de values-production.yaml
	@C=$$(git log -1 --format=%H -- $(PROD_VALUES)); git revert --no-edit $$C && git push && echo "Annulé : $$C"

loadtest: ## Charge + preuve « zéro erreur » (make loadtest URL=http://fraud-sms.127.0.0.1.nip.io D=120)
	$(PYTHON) scripts/loadgen.py --url $(or $(URL),http://localhost:8000) --duration $(or $(D),60) --concurrency $(or $(C),8)

loadtest-k8s: ## Charge dans le cluster (Job busybox) pour déclencher le HPA
	-kubectl delete -f k8s/tools/loadgen-job.yaml --ignore-not-found >/dev/null
	kubectl apply -f k8s/tools/loadgen-job.yaml

hpa-watch: ## Observe le HPA de production
	kubectl -n production get hpa,deploy -w

retrain-now: ## Lance tout de suite le réentraînement planifié de staging (sans attendre dimanche)
	kubectl -n staging create job --from=cronjob/fraud-sms-retrain retrain-manuel-$$(date +%s)

retrain-status: ## CronJob de réentraînement et derniers Jobs d'entraînement
	kubectl -n staging get cronjob,jobs -l app.kubernetes.io/component=model-job

trace: ## Traçabilité de la production : commit -> image -> run MLflow -> données
	@./scripts/trace.sh
