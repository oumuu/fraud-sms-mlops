# Sécurité de la plateforme fraud-sms

Ce document décrit les protections en place, couche par couche. Pour chaque point, il indique **le fichier qui l'implémente** et **la commande qui le démontre**.

## 1. Images

| Mesure | Où | Preuve |
|---|---|---|
| Build multi-stage : pas de compilateur, de cache pip ni de pip dans l'image finale | `docker/*.Dockerfile` | `make sizes` |
| Base `python:3.12.8-slim-bookworm` + `apt-get upgrade` | idem | rapports Trivy |
| Utilisateur non-root (uid 10001, `USER 10001:10001`) | idem | `docker run --rm --entrypoint id <image>` |
| `.dockerignore` en liste blanche, propre à chaque image | `docker/*.Dockerfile.dockerignore` | aucun `secrets/` ni `.git` dans l'image |
| Tags immuables `1.0.0-<sha7>` et `sha-<sha7>`, jamais `latest` | `Makefile`, `ci.yml` | `curl localhost:5001/v2/fraud-sms-api/tags/list` |
| Scan **Trivy bloquant sur CRITICAL** en CI (correctifs disponibles uniquement) | `.github/workflows/ci.yml` | un job en échec bloque le push et le déploiement |
| Rapports avant/après | `security/trivy/scan.sh` → `security/trivy/reports/` | `make trivy` |

Les deux rapports portent sur des images différentes :
- le rapport **avant** analyse `docker/api.naive.Dockerfile` : image `python:3.12` complète, root, `COPY . .` ;
- le rapport **après** analyse les images livrées.

Les chiffres sont à reporter dans le rapport après `make trivy`.

## 2. Secrets

- **Aucun secret dans Git.**
  - `.gitignore` exclut `secrets/*`, `.env`, `*.pem`, `*.key` et `kubeconfig*`.
  - `scripts/gen-secrets.sh` génère des valeurs aléatoires en local.
- **Compose et Swarm** : `secrets:` montés dans `/run/secrets/…`. Les applications lisent `*_FILE` (`app/config.py`, `src/mlflow/entrypoint.py`). Le mot de passe PostgreSQL n'apparaît donc ni dans `docker inspect` ni dans `ps`.
- **Kubernetes** :
  - `k8s/create-secrets.sh` crée les Secrets depuis `secrets/*.txt`, hors de Git et d'Argo CD ;
  - le chart a `secret.create: false` par défaut ;
  - le Secret est monté **en fichier**, en lecture seule (`/var/run/secrets/fraud-sms/admin-token`), et non en variable d'environnement.
- **Évolution prévue en production réelle** : Sealed Secrets ou External Secrets Operator. Ils permettraient de versionner des secrets chiffrés tout en gardant Argo CD comme source de vérité.

## 3. Pod Security Admission

Le niveau est fixé par namespace dans `k8s/cluster/namespaces.yaml` :

| Namespace | enforce | Raison |
|---|---|---|
| `production`, `staging` | **restricted** | nos Pods respectent tout le profil |
| `mlops` | baseline (warn restricted) | les images PostgreSQL et MinIO tournent en non-root mais gardent quelques exigences d'écriture |
| `monitoring` | privileged | node-exporter a besoin d'accéder à l'hôte |

Pour être conformes au profil *restricted*, les Pods de l'API et des Jobs (`helm/fraud-sms/values.yaml`) ont :
- `runAsNonRoot` ;
- `seccompProfile: RuntimeDefault` ;
- `allowPrivilegeEscalation: false` ;
- `capabilities.drop: [ALL]` ;
- `readOnlyRootFilesystem: true`, avec un `emptyDir` pour `/tmp`.

**Démonstration :** un Pod privilégié est refusé par l'admission.

```bash
kubectl -n production run test --image=busybox:1.37.0 --overrides='{"spec":{"containers":[{"name":"t","image":"busybox:1.37.0","securityContext":{"privileged":true}}]}}'
# Error from server (Forbidden): pods "test" is forbidden: violates PodSecurity "restricted:latest" ...
```

## 4. NetworkPolicy

La politique commence par un **deny-all** (Ingress et Egress), puis ouvre le strict nécessaire. La liste complète est dans `docs/architecture.md` §5. minikube est démarré avec **Calico** : sans CNI compatible, les NetworkPolicy seraient ignorées.

Fichiers :
- `helm/fraud-sms/templates/networkpolicy.yaml` (staging et production) ;
- `k8s/platform/networkpolicies.yaml` (mlops).

**Démonstration :**

```bash
# Depuis un Pod API : MLflow répond, PostgreSQL et Internet sont bloqués
POD=$(kubectl -n production get pod -l track=stable -o name | head -1)
kubectl -n production exec $POD -- python -c "import urllib.request as u; print(u.urlopen('http://mlflow.mlops:5000/health', timeout=3).status)"   # 200
kubectl -n production exec $POD -- python -c "import socket; socket.create_connection(('postgres.mlops', 5432), 3)"                   # timeout
kubectl -n production exec $POD -- python -c "import urllib.request as u; u.urlopen('https://example.com', timeout=3)"               # timeout
```

## 5. RBAC

- **ServiceAccount de l'API** (`fraud-sms`) :
  - aucun Role ni RoleBinding ;
  - `automountServiceAccountToken: false`, donc même en cas de compromission de l'API, aucun jeton n'est disponible dans le Pod.
- **Utilisateur `data-scientist`** (`security/rbac/data-scientist.yaml`) :
  - lecture seule (`get`, `list`, `watch`) dans `production` sur Pods, journaux, Deployments, HPA, Jobs, Ingress ;
  - **pas** d'accès aux Secrets ;
  - aucun droit dans les autres namespaces.
- `security/rbac/make-user-kubeconfig.sh` crée un **vrai** certificat client signé par le cluster (CSR Kubernetes). On peut ainsi se connecter en tant que data-scientist, et pas seulement simuler avec `--as`.

```bash
make rbac && make rbac-check
./security/rbac/make-user-kubeconfig.sh
KUBECONFIG=security/rbac/kubeconfig-data-scientist kubectl -n production get pods   # OK
KUBECONFIG=security/rbac/kubeconfig-data-scientist kubectl -n production delete pod --all   # Forbidden
```

## 6. Chaîne de livraison

- Un ruleset sur `main` impose une PR et la revue des Code Owners. Seul le bot GitHub Actions peut contourner cette règle, pour mettre à jour le tag de staging.
- `.github/CODEOWNERS` impose une revue de `values-production.yaml`.
- La production ne change **que** par un commit relu : Argo CD est en self-heal, donc toute modification manuelle (`kubectl edit`) est annulée.
- Les actions GitHub tierces sensibles sont épinglées par SHA, par exemple `aquasecurity/trivy-action@a9c7b0f…`.
- L'endpoint `/admin/reload` de l'API exige un jeton Bearer, comparé en temps constant (`hmac.compare_digest`).
