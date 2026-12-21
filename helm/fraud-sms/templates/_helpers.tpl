{{/* Nom de base des objets (un seul déploiement du chart par namespace) */}}
{{- define "fraud-sms.fullname" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 50 | trimSuffix "-" -}}
{{- end -}}

{{/* Étiquettes communes à tous les objets */}}
{{- define "fraud-sms.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
app.kubernetes.io/name: {{ include "fraud-sms.fullname" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/part-of: fraud-sms
app.kubernetes.io/managed-by: {{ .Release.Service }}
environment: {{ .Values.config.environment }}
{{- end -}}

{{/* Étiquettes de sélection (ne jamais les modifier : elles sont immuables dans un Deployment) */}}
{{- define "fraud-sms.selectorLabels" -}}
app.kubernetes.io/name: {{ include "fraud-sms.fullname" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "fraud-sms.serviceAccountName" -}}
{{- if .Values.serviceAccount.create -}}{{ include "fraud-sms.fullname" . }}{{- else -}}default{{- end -}}
{{- end -}}

{{/* Image de l'API pour une piste (stable | canary) ; le canary reprend le tag stable s'il est vide */}}
{{- define "fraud-sms.image" -}}
{{- $root := index . 0 -}}{{- $track := index . 1 -}}
{{- $tag := (index $root.Values $track).image.tag | default $root.Values.stable.image.tag -}}
{{- printf "%s:%s" $root.Values.image.repository $tag -}}
{{- end -}}

{{/* Contexte de sécurité d'un conteneur « restricted » */}}
{{- define "fraud-sms.jobPodSecurity" -}}
automountServiceAccountToken: false
securityContext:
  {{- toYaml .Values.podSecurityContext | nindent 2 }}
{{- end -}}
