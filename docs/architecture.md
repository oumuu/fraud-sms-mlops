# Architecture

## 1. Vue d'ensemble : cycle de vie d'un modèle

```mermaid
sequenceDiagram
  autonumber
  actor Dev as Développeur
  participant GH as GitHub (main)
  participant CI as GitHub Actions
  participant REG as ghcr.io
  participant ARGO as Argo CD
  participant JOB as Job d'entraînement (staging)
  participant ML as MLflow (registre)
  participant STG as API staging
  participant PRD as API production

  Dev->>GH: git push
  GH->>CI: workflow ci
  CI->>CI: ruff + pytest + porte F1 ≥ 0,90
  CI->>REG: images 1.0.0-<sha> (Trivy : 0 CRITICAL)
  CI->>GH: commit « staging.api.tag = 1.0.0-<sha> »
  ARGO->>GH: lit values-staging.yaml
  ARGO->>JOB: PreSync : lance le Job
  JOB->>ML: run + version N, alias challenger et git_<sha>
  ARGO->>STG: rolling update (maxUnavailable 0)
  STG->>ML: charge fraud-sms@challenger
  Dev->>GH: PR « canary 10 % » (workflow promote)
  ARGO->>PRD: Deployment canary (modèle git_<sha>) + Ingress canary-weight 10
  Dev->>Dev: make canary-analysis -> PROMOUVOIR
  Dev->>GH: PR « promote »
  ARGO->>ML: PreSync : alias champion = git_<sha>
  ARGO->>PRD: la piste stable prend la nouvelle image et recharge champion
```

## 2. Docker Compose (phase B)

```mermaid
flowchart TB
  subgraph mlops[réseau mlops]
    pg[(postgres<br/>vol. pgdata)]
    minio[(minio<br/>vol. miniodata)]
    trainer[trainer<br/>Job unique]
    jupyter[jupyter<br/>127.0.0.1:8888]
  end
  subgraph serving[réseau serving]
    api[api :8000]
  end
  subgraph tools[réseau tools]
    registry[(registry<br/>127.0.0.1:5001)]
  end
  mlflow[mlflow :5050]
  mlflow --- mlops
  mlflow --- serving
  trainer --> mlflow
  jupyter --> mlflow
  api --> mlflow
  mlflow --> pg
  mlflow --> minio
```

- Seuls l'API (8000) et l'interface MLflow (5050) sont publiés. Le registre et Jupyter n'écoutent que sur 127.0.0.1.
- L'API ne voit que MLflow, qui sert les artefacts avec `--serve-artifacts`. L'API n'a donc besoin ni des identifiants MinIO ni de ceux de PostgreSQL.

## 3. Docker Swarm (phase C)

```mermaid
flowchart LR
  subgraph m1[manager-1 = docker-desktop<br/>labels storage, edge]
    pg[(postgres)]; mi[(minio)]; ml[mlflow :5050 host]; gw[gateway nginx :8000 host]; rg[(registry :5001)]
  end
  subgraph m2[manager-2 dind]; end
  subgraph m3[manager-3 dind]; end
  subgraph w1[worker-1 dind<br/>compute=true]; a1[api]; end
  subgraph w2[worker-2 dind<br/>compute=true]; a2[api]; a3[api]; end
  gw -->|VIP fraud_api| a1 & a2 & a3
  a1 & a2 & a3 --> ml
```

- Il y a 3 managers, ce qui donne un quorum Raft qui tolère la perte d'un manager.
- Les 3 réplicas de l'API sont contraints sur les workers (`node.role==worker`, `compute==true`).
- Les données sont épinglées sur le nœud portant le label `storage` : les volumes locaux ne suivent pas les tâches d'un nœud à l'autre.

## 4. Kubernetes (phase D)

```mermaid
flowchart TB
  user((client)) --> ing[ingress-nginx]
  subgraph production[namespace production · PSA restricted]
    ing -->|90 %| svcS[svc fraud-sms-stable] --> depS[Deployment stable<br/>champion · HPA 2-6 · PDB]
    ing -->|10 % canary-weight| svcC[svc fraud-sms-canary] --> depC[Deployment canary<br/>git_sha]
    jobP[Job PreSync promote]
  end
  subgraph staging[namespace staging · PSA restricted]
    depT[Deployment stable<br/>challenger]; jobT[Job PreSync train]
  end
  subgraph mlops[namespace mlops]
    mlf[mlflow] --> pg[(postgres StatefulSet)]
    mlf --> mi[(minio PVC)]
  end
  subgraph monitoring
    prom[Prometheus] --> graf[Grafana]; prom --> am[Alertmanager]
  end
  subgraph argocd
    argo[Argo CD]
  end
  depS & depC & depT & jobT & jobP -->|NetworkPolicy : seul flux sortant autorisé| mlf
  prom -.->|ServiceMonitor /metrics| depS & depC & depT
  prom -.-> argo
  argo -.->|sync + self-heal| production & staging & mlops & monitoring
```

### Pourquoi deux Deployments pour le canary ?

Le canary par **poids d'Ingress** (`nginx.ingress.kubernetes.io/canary-weight`) donne un pourcentage exact, même avec un seul Pod canary. Le découpage par nombre de réplicas demanderait 9 Pods stables pour 1 canary afin d'atteindre 10 %, ce qui est impossible avec 8 Go de RAM. Chaque piste a son propre Service. Un Service « parapluie » `fraud-sms` sélectionne les deux pistes pour Prometheus. Les métriques portent le label `track`, ce qui permet de comparer stable et canary.

### Identité des modèles (alias MLflow)

| Alias | Posé par | Lu par |
|---|---|---|
| `git_<sha7>` | Job d'entraînement (staging) ou trainer Compose/Swarm | canary de production |
| `challenger` | Job d'entraînement | API staging |
| `champion` | Job `promote` (PreSync, à partir de `modelPromotion.gitSha` dans Git) ; au premier entraînement s'il n'existe pas | API production stable, Compose, Swarm |

L'alias `champion` n'est donc jamais déplacé à la main : chaque déplacement correspond à un commit relu dans une PR. Le Pod stable porte l'annotation `fraud-sms/champion-git-sha`. Quand elle change, Kubernetes fait un rolling update et les nouveaux Pods chargent le nouveau champion.

## 5. Flux réseau autorisés (NetworkPolicy)

| De | Vers | Port |
|---|---|---|
| ingress-nginx | API (staging, production) | 8000 |
| monitoring (Prometheus) | API | 8000 |
| API, Jobs train/promote | mlops/mlflow | 5000 |
| ingress-nginx | mlops/mlflow | 5000 |
| mlflow | postgres | 5432 |
| mlflow | minio | 9000 |
| tous | kube-dns | 53 UDP/TCP |
| *tout le reste* | — | **refusé** (deny-all) |
