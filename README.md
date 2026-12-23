# fraud-sms — Plateforme MLOps de détection de SMS frauduleux

Module *Conteneurisation et orchestration* (ITMA 2026-2027), **sujet 3**.

Le projet couvre la chaîne complète :

1. un modèle scikit-learn est entraîné ;
2. il est suivi et versionné dans **MLflow** (métadonnées dans PostgreSQL, artefacts dans MinIO) ;
3. il est servi par une **API FastAPI** ;
4. la plateforme est déployée trois fois : **Docker Compose**, **Docker Swarm** (3 managers + 2 workers) et **Kubernetes** (Helm + Argo CD) ;
5. la mise en production passe par une **CI/CD GitOps** avec **canary 10 % → 50 %**, **monitoring** Prometheus/Grafana et **sécurité** (Pod Security restricted, NetworkPolicy, RBAC, Trivy).

```mermaid
flowchart LR
  dev[git push] --> ci[GitHub Actions<br/>lint · tests · porte F1 · build · Trivy]
  ci -->|images semver+sha| ghcr[(ghcr.io)]
  ci -->|commit du tag| git[(Git : values-staging.yaml)]
  git --> argo[Argo CD<br/>self-heal]
  argo --> stg[staging<br/>Job d'entraînement + API challenger]
  stg -->|PR de promotion| prod[production<br/>stable champion + canary 10/50 %]
  stg & prod --> mlflow[MLflow<br/>PostgreSQL + MinIO]
  prod --> prom[Prometheus/Grafana<br/>alertes]
```

| | |
|---|---|
| Modèles comparés | TF-IDF + Naive Bayes, TF-IDF (mots + caractères) + Régression logistique, TF-IDF + SVM linéaire calibré |
| Données | UCI *SMS Spam Collection* (5 574 SMS, anglais) + `data/sms_fr.csv` (162 SMS en français, contexte Mali) |
| Résultat mesuré | F1 spam 0,971 (Naive Bayes, précision 0,993, rappel 0,950). Le modèle est retenu et enregistré `fraud-sms` |
| Identité d'un modèle | alias MLflow `git_<sha7>`. Le tag d'image `1.0.0-<sha7>` porte le même commit |
| API | `POST /predict`, `POST /predict/batch`, `GET /health`, `GET /ready`, `GET /model-info`, `GET /metrics`, interface web `/` |

![Interface web de l'API](docs/img/interface.png)

---

## Sommaire

0. [Organisation de l'équipe](#0-organisation-de-léquipe)
1. [Poste vierge : installation](#1-poste-vierge--installation)
2. [Phase A : code, tests, images](#2-phase-a--code-tests-images)
3. [Phase B : Docker Compose](#3-phase-b--docker-compose)
4. [Phase C : Docker Swarm](#4-phase-c--docker-swarm-3-managers--2-workers)
5. [Phase D : Kubernetes, Helm, Argo CD](#5-phase-d--kubernetes-helm-argo-cd)
6. [Phase E : CI/CD, canary, rollback](#6-phase-e--cicd-canary-rollback)
7. [Phase F : observabilité et sécurité](#7-phase-f--observabilité-et-sécurité)
8. [Arborescence](#8-arborescence)
9. [Dépannage](#9-dépannage)

Documents liés :
- [docs/rapport.pdf](docs/rapport.pdf) : le rapport ;
- [docs/architecture.md](docs/architecture.md) : les schémas ;
- [security/README.md](security/README.md) : la sécurité.

---

## 0. Organisation de l'équipe

Chaque membre committe **son** domaine, avec des messages `type(domaine): …`. Le jury lit l'historique Git.

| Domaine | Responsable | Fichiers principaux |
|---|---|---|
| ML & MLflow | Oumou N'Diaye | `src/trainer/`, `src/mlflow/`, `data/`, `notebooks/` |
| API & images | Adam Bouno Kampo | `src/api/`, `docker/`, `tests/`, `compose.yaml`, `security/trivy/` |
| Orchestration & sécurité | Asseyni Sogoba | `swarm/`, `k8s/`, `helm/`, `security/rbac/` |
| CI/CD, GitOps & observabilité | Ibrahima Farota | `.github/`, `k8s/argocd/`, `scripts/gitops*`, `scripts/canary_analysis.py`, `monitoring/` |

---

## 1. Poste vierge : installation

Ces instructions ont été écrites pour un **Mac Apple Silicon avec 8 Go de RAM**. Sous Linux, remplacez `brew` par le gestionnaire de paquets de votre distribution.

> **Ressources.** Avec 8 Go de RAM, ne faites tourner **qu'une phase à la fois** : `make down` avant Swarm, `make swarm-down` avant Kubernetes.
> Dans Docker Desktop → *Settings → Resources*, réglez **Memory ≥ 6 Go** et **Disk ≥ 40 Go**.
> Il faut aussi environ **15 Go libres** sur le disque.

```bash
# Outils
brew install --cask docker              # puis lancer Docker Desktop une fois
brew install kubectl helm k3d gh git python@3.12 jq

# Vérifications
docker version && kubectl version --client && helm version && k3d version && gh --version
```

Versions utilisées :

| Outil | Version |
|---|---|
| Python | 3.12 |
| MLflow | 3.18.2 |
| scikit-learn | 1.6.1 |
| FastAPI | 0.168.3 |
| k3d | v5.9 (k3s v1.35) |
| Helm | v4 |
| Argo CD | v3.6.7 |
| kube-prometheus-stack | 96.9.1 |
| Trivy | 0.77 |

```bash
git clone https://github.com/oumuu/fraud-sms-mlops.git
cd fraud-sms-mlops
make help                   # toutes les commandes, groupées par phase
# Seulement pour déployer depuis un fork : make set-repo GITHUB_OWNER=<votre-compte-github>
make secrets                # génère secrets/*.txt (mots de passe aléatoires, ignorés par Git)
make data                   # télécharge le jeu UCI et vérifie son empreinte SHA-256
```

**Aucun secret n'est dans Git.**
- `secrets/` est ignoré par Git.
- Kubernetes reçoit les secrets via `make k8s-secrets`, et Swarm via `make swarm-secrets`.
- Les mots de passe n'apparaissent ni dans les variables d'environnement ni dans la ligne de commande des conteneurs : ils sont lus depuis des fichiers (`*_FILE`).

---

## 2. Phase A : code, tests, images

```bash
make venv && source .venv/bin/activate
make lint                   # ruff
make test                   # 25 tests : API, données, gitops_set, qualité du modèle (F1 ≥ 0,90)
```

Quatre images sont construites, chacune avec ses propres caractéristiques :

| Image | Base | Points clés |
|---|---|---|
| `fraud-sms-api` | python:3.12.8-slim | multi-stage, utilisateur 10001, pas de pip ni de compilateur, `HEALTHCHECK /health` |
| `fraud-sms-trainer` | python:3.12.8-slim | données téléchargées et vérifiées **au build** (image reproductible) |
| `fraud-sms-mlflow` | python:3.12.8-slim | serveur MLflow + psycopg2 + boto3, création du bucket au démarrage |
| `fraud-sms-jupyter` | python:3.12.8-slim | JupyterLab pour l'exploration (jeton lu dans un secret) |

Tags immuables :
- localement : `1.0.0-<sha7>` (fichier `VERSION` + commit) ;
- en CI : `1.0.0-<sha7>` et `sha-<sha7>`.

Le tag `latest` n'est jamais utilisé.

```bash
make build                  # docker compose build
make sizes                  # image naïve (python:3.12 complet, root, COPY .) contre image optimisée
make trivy                  # rapports avant/après dans security/trivy/reports/
```

---

## 3. Phase B : Docker Compose

```bash
make up                     # postgres, minio, mlflow, trainer (Job unique), api, registry, jupyter
make ps
```

L'API ne démarre qu'après la fin du trainer (`service_completed_successfully`). Les accès sont les suivants :

| Service | URL | Publié ? |
|---|---|---|
| API + interface de test | http://localhost:8000 | oui |
| MLflow UI | http://localhost:5050 (le port 5000 est occupé par AirPlay sur Mac) | oui |
| Registre d'images | 127.0.0.1:5001 | local uniquement |
| Jupyter | http://127.0.0.1:8888 (jeton dans `secrets/jupyter_token.txt`) | local uniquement |
| PostgreSQL, MinIO | aucun port publié | non |

Le service est découpé en deux réseaux :
- `mlops` relie postgres, minio, mlflow, trainer et jupyter ;
- `serving` relie mlflow et l'API.

L'API n'a donc **aucune route** vers PostgreSQL ni vers MinIO.

```bash
curl -s localhost:8000/predict -H 'content-type: application/json' \
  -d '{"text":"Felicitations ! Vous avez gagne 500 000 FCFA, envoyez votre code Orange Money"}'
curl -s localhost:8000/model-info        # version, alias, commit, F1, run MLflow
make demo-persistence       # down puis up : même version de modèle (volumes pgdata + miniodata)
make push                   # pousse les images versionnées dans le registre local
curl -s localhost:5001/v2/fraud-sms-api/tags/list
make backup                 # pg_dump + archives des volumes dans backups/<horodatage>
make down
```

**Voir la comparaison des 3 modèles dans MLflow** (http://localhost:5050) : MLflow 3 s'ouvre sur l'onglet *GenAI*, qui ne concerne pas ce projet.

1. Cliquez sur **Model training** en haut à gauche, puis sur l'expérience **fraud-sms** et sur **Training runs**.
2. Ouvrez le run `entrainement-<commit>` : sa **description** contient le tableau comparatif, et ses métriques reprennent celles de chaque modèle.
3. Cliquez sur **+** à gauche du run pour afficher les 3 modèles. Cochez-les puis cliquez sur **Compare** pour les graphiques.
4. Le modèle retenu est dans **Models → fraud-sms**, avec ses alias (`champion`, `challenger`, `git_<sha>`).

![Comparaison des modèles dans MLflow](docs/img/mlflow-comparaison.png)

---

## 4. Phase C : Docker Swarm (3 managers + 2 workers)

```bash
make swarm-up               # docker-desktop = manager 1, 4 nœuds docker:dind (manager-2/3, worker-1/2)
make swarm-registry         # registre du cluster sur le port 5001
make swarm-push             # images -> registre du cluster
make swarm-secrets          # secrets Swarm (docker secret create)
make swarm-deploy
make swarm-status           # 3 réplicas de l'API, uniquement sur les workers
```

Démonstrations :

```bash
make loadtest D=120 &                   # trafic continu pendant les opérations
make swarm-drain NODE=worker-1          # les réplicas migrent, sans aucune erreur côté client
make swarm-undrain NODE=worker-1
make swarm-rollback-demo                # version défectueuse (/health en 503) -> rollback automatique
make swarm-rm && make swarm-down
```

La mise à jour est configurée ainsi : `parallelism: 1`, `order: start-first`, `failure_action: rollback`, `monitor: 60s`. Le mode `start-first` démarre le nouveau réplica avant d'arrêter l'ancien : c'est l'équivalent Swarm de `maxUnavailable: 0`.

---

## 5. Phase D : Kubernetes, Helm, Argo CD

### 5.1 Prérequis GitHub (une seule fois)

1. Poussez le dépôt sur GitHub.
2. Dans *Settings → Actions → General*, cochez **« Allow GitHub Actions to create and approve pull requests »** et *Workflow permissions* = **Read and write**.
3. Après la première CI, rendez **publics** les trois paquets `fraud-sms-*` (*Packages → Package settings → Change visibility*). Sinon le cluster ne pourra pas les télécharger.
4. Protégez la production avec un **ruleset** (*Settings → Rules → Rulesets*) ciblant `main`.
   - Cochez *Require a pull request before merging* et *Require review from Code Owners*. `.github/CODEOWNERS` désigne alors les relecteurs de `values-production.yaml`.
   - Ajoutez **GitHub Actions** dans *Bypass list*. Sans cela, le commit automatique de la CI dans `values-staging.yaml` serait refusé.
   - Si votre compte ne propose pas cette option, ne cochez pas *Require a pull request*. La règle « la production change uniquement par PR » reste respectée par les outils : le workflow *promote* et `make canary-*` ouvrent toujours une PR.

### 5.2 Cluster

```bash
make k8s-up                 # k3d (Kubernetes allégé) + ingress-nginx ; NetworkPolicy et metrics-server inclus
make k8s-secrets            # namespaces (Pod Security) + secrets créés depuis secrets/*.txt
make monitoring-install     # Prometheus, Grafana, Alertmanager + règles et tableau de bord
make argocd-install
make argocd-apps            # applications platform, monitoring-config, fraud-sms-staging, fraud-sms-production
make k8s-down               # à la fin : supprime le cluster et libère la RAM
```

Argo CD synchronise tout depuis Git :

- **platform** (`k8s/platform/`) : MLflow, PostgreSQL (StatefulSet) et MinIO dans le namespace `mlops` ;
- **fraud-sms-staging** : le chart, avec un Job d'entraînement en *PreSync*. Le Job enregistre le modèle du commit sous les alias `challenger` et `git_<sha>`. L'API staging sert ensuite `challenger` ;
- **fraud-sms-production** : l'API stable sert `champion`. Le canary éventuel sert `git_<sha>`.

> Au tout début, `values-production.yaml` contient le tag provisoire `1.0.0-local`, qui n'existe pas sur ghcr.io : les Pods de production restent en `ImagePullBackOff`. C'est normal. Dès que la première CI est verte et que staging tourne, lancez `make prod-init` (ou le workflow *promote* → `init`) et fusionnez la PR.

| URL (port 80 du Mac relié au cluster) | |
|---|---|
| http://fraud-sms.127.0.0.1.nip.io | API production |
| http://staging.fraud-sms.127.0.0.1.nip.io | API staging |
| http://mlflow.127.0.0.1.nip.io | MLflow |
| http://grafana.127.0.0.1.nip.io | Grafana (admin / `secrets/grafana_admin_password.txt`) |
| http://prometheus.127.0.0.1.nip.io | Prometheus |
| `make argocd-password` puis `kubectl -n argocd port-forward svc/argocd-server 8080:443` | Argo CD sur https://localhost:8080 |

```bash
make selfheal-demo          # suppression manuelle du Deployment de production -> Argo CD le recrée
make rbac && make rbac-check
make helm-lint              # lint + rendu du chart pour les deux environnements
```

**Sans GitHub (hors ligne)** : `make k8s-images` copie les images construites localement dans le cluster k3d. `make k8s-local` déploie ensuite avec Helm directement.

> Attention : `APP_TAG` doit être identique entre `make k8s-images` et `make k8s-local`. Il vaut `VERSION-<sha du commit>`, donc refaites `make k8s-images` après chaque commit.

### 5.3 Réentraînement planifié

Les arnaques évoluent : en staging, un CronJob (`fraud-sms-retrain`) réentraîne le modèle chaque dimanche à 2 h (heure de Bamako). Le nouveau modèle passe la même porte de qualité (F1 ≥ 0,90) et reçoit l'alias `challenger`. Il ne touche ni `champion`, ni l'alias `git_<commit>` du modèle d'origine : il n'atteint la production qu'après le canary. Dans MLflow, l'exécution s'appelle `reentrainement-planifie-<date>` et la version porte le tag `trigger=scheduled`.

```bash
make retrain-now      # lance le réentraînement tout de suite, sans attendre dimanche
make retrain-status   # CronJob et derniers Jobs d'entraînement
```

Le planning se règle dans `retraining.schedule` (fichier de valeurs du chart).

---

## 6. Phase E : CI/CD, canary, rollback

### CI (`.github/workflows/ci.yml`), à chaque push sur `main`

```mermaid
flowchart LR
  A[lint + tests] --> C
  B[entraînement<br/>porte F1 ≥ 0,90] --> C[build images<br/>Trivy : CRITICAL = échec]
  C --> D[push ghcr.io<br/>amd64 + arm64]
  D --> E[commit du tag dans<br/>values-staging.yaml]
  E --> F[Argo CD synchronise staging]
```

### Promotion en production (par pull request)

Le workflow *promote* (onglet Actions → *Run workflow*) accepte `init`, `canary-10`, `canary-50`, `promote` ou `abort`. Les cibles `make canary-*` produisent le même résultat. Chaque étape ouvre **une PR**, qui est relue puis fusionnée. Argo CD l'applique ensuite.

```bash
make prod-init             # UNE SEULE FOIS, après la 1re CI verte : la production prend la version de staging
make canary-start           # PR : canary = image + modèle du commit de staging, 10 % du trafic
make loadtest URL=http://fraud-sms.127.0.0.1.nip.io D=300
make canary-analysis        # compare canary et stable (taux d'erreur, p95) -> PROMOUVOIR / ABANDONNER
make canary-50              # PR : 50 %
make canary-promote         # PR : l'image devient stable, le modèle devient « champion » (Job PreSync)
```

Le **critère de promotion** est vérifié par `scripts/canary_analysis.py`, sur une fenêtre de 10 minutes et au moins 50 requêtes vers le canary. La promotion n'est accordée que si les quatre conditions suivantes sont réunies :
- taux d'erreur 5xx du canary ≤ 2 % ;
- taux d'erreur 5xx du canary ≤ celui du stable + 1 point ;
- p95 du canary ≤ 300 ms ;
- p95 du canary ≤ 1,2 × p95 du stable.

S'il y a trop peu de trafic, le script répond ATTENDRE. L'alerte `FraudSmsCanaryWorseThanStable` applique la même règle « + 1 point » en continu.

**Démonstration d'abandon :**

```bash
make canary-start-faulty    # canary qui renvoie 30 % d'erreurs 500
make loadtest URL=http://fraud-sms.127.0.0.1.nip.io D=180
make canary-analysis        # -> ABANDONNER (code de sortie 1)
make canary-abort           # 100 % du trafic revient au stable
```

**Rollback GitOps :** `make rollback-git` fait un `git revert` du dernier changement de production. Argo CD remet alors l'ancienne version en place, en rolling update avec `maxUnavailable: 0`.

**Traçabilité :** `make trace` remonte de la production à l'origine du modèle : commit → image → version MLflow → run → empreinte des données.

---

## 7. Phase F : observabilité et sécurité

**Grafana**, tableau de bord *Fraud SMS* :
- trafic, latence p50/p95 et taux d'erreur, par piste (stable ou canary) ;
- **part de spam par version de modèle** ;
- Pods prêts et répliques HPA ;
- état de synchronisation et de santé des applications Argo CD.

**Alertes** (`monitoring/alerts/prometheus-rules.yaml`) :

| Alerte | Condition |
|---|---|
| `FraudSmsHighErrorRate` | taux d'erreur > 2 % pendant 5 min |
| `FraudSmsSpamRatioAbnormal` | la part de spam prédite s'écarte de plus de 15 points de celle des données d'entraînement (13,2 %), sur 30 min et pendant 15 min |
| `FraudSmsHighLatencyP95` | p95 > 300 ms pendant 5 min |
| `FraudSmsNoReadyPod` | aucun Pod prêt pendant 2 min |
| `FraudSmsCanaryWorseThanStable` | taux d'erreur du canary > taux du stable + 1 point pendant 3 min |
| `ArgoCDAppOutOfSync` | application Argo CD désynchronisée pendant 5 min |
| `ArgoCDAppDegraded` | application Argo CD dégradée ou manquante pendant 2 min |

**Sécurité** (détails dans [security/README.md](security/README.md)) :
- Pod Security **restricted** sur staging et production ;
- NetworkPolicy **deny-all**, puis des ouvertures minimales ;
- ServiceAccount de l'API **sans aucun droit** et sans jeton monté ;
- rôle **lecture seule** `data-scientist` sur production ;
- Trivy bloquant sur CRITICAL ;
- conteneurs non-root, système de fichiers en lecture seule, capabilities supprimées.

```bash
make loadtest-k8s && make hpa-watch     # montée en charge : le HPA passe de 2 à 6 Pods
```

---

## 8. Arborescence

```
.
├── src/
│   ├── trainer/fraudsms/   data.py, pipelines.py, train.py, promote.py, registry.py
│   ├── api/app/            main.py, model_store.py, config.py, metrics.py, schemas.py, static/
│   └── mlflow/             entrypoint.py (serveur MLflow + PostgreSQL + MinIO)
├── data/                   download_data.py (UCI vérifié par SHA-256), sms_fr.csv
├── tests/                  API, données, gitops_set, qualité du modèle
├── docker/                 *.Dockerfile + .dockerignore dédiés, api.naive.Dockerfile (comparaison)
├── compose.yaml            phase B
├── swarm/                  cluster-up.sh, stack.yml, gateway.conf, secrets
├── k8s/
│   ├── cluster/            namespaces + Pod Security
│   ├── platform/           MLflow, PostgreSQL, MinIO, NetworkPolicy du namespace mlops
│   ├── argocd/             AppProject + Applications
│   └── tools/              Job de charge
├── helm/fraud-sms/         Deployment (stable/canary), Service, Ingress, ConfigMap, Secret, HPA, PDB,
│                           NetworkPolicy, ServiceMonitor, Jobs d'entraînement et de promotion
├── monitoring/             valeurs kube-prometheus-stack, alertes, tableau de bord Grafana
├── security/               rbac/, trivy/ (scan.sh + rapports)
├── scripts/                gitops_set.py, canary_analysis.py, loadgen.py, backup/restore, trace…
├── .github/                workflows ci.yml et promote.yml, CODEOWNERS
├── docs/                   rapport.pdf, architecture.md, img/
├── notebooks/              exploration.ipynb
├── Makefile                toutes les commandes (make help)
└── VERSION                 version sémantique de l'application
```

---

## 9. Dépannage

| Symptôme | Cause et solution |
|---|---|
| `make k8s-up` échoue : port 80 occupé | Un autre programme utilise le port 80 : arrêtez-le, ou supprimez un ancien cluster avec `make k8s-down`. |
| Pods en `ImagePullBackOff` | Les paquets GHCR sont encore privés : rendez-les publics. Ou bien `APP_TAG` diffère entre `make k8s-images` et le chart. |
| Le Mac chauffe, `kubectl` répond « TLS handshake timeout » | Le nœud est saturé : le HPA ajoute alors des Pods, ce qui aggrave la charge. Une phase à la fois (`helm uninstall fraud-sms-staging -n staging` pendant les tests de production), Docker Desktop limité à 4 CPU, et `k3d cluster stop fraud` dès la fin des tests (`k3d cluster start fraud` pour reprendre). |
| Pods de production `Pending` | Mémoire insuffisante : arrêtez Compose et Swarm, ou réduisez `autoscaling.minReplicas`. |
| API `ready: false` | MLflow n'est pas encore prêt, ou l'alias demandé n'existe pas. L'API réessaie toutes les 5 s : consultez `kubectl logs`. |
| `*.nip.io` ne répond pas | Vérifiez que le cluster tourne (`kubectl get nodes`). Certains réseaux bloquent nip.io : ajoutez les noms dans `/etc/hosts` avec 127.0.0.1. |
| L'image `minio/minio` est introuvable | L'image officielle n'est plus publiée sur Docker Hub. Le projet utilise `bitnamilegacy/minio` (amd64 et arm64, non-root). |
| Le port 5000 est occupé | Sur Mac, AirPlay utilise le port 5000 : MLflow est publié sur 5050. |
