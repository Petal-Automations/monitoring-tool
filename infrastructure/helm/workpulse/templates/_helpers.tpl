{{- define "workpulse.labels" -}}
app.kubernetes.io/name: workpulse
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Values.image.tag | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/* Called with (list $ "component") */}}
{{- define "workpulse.selector" -}}
app.kubernetes.io/name: workpulse
app.kubernetes.io/instance: {{ (index . 0).Release.Name }}
app.kubernetes.io/component: {{ index . 1 }}
{{- end }}

{{- define "workpulse.tag" -}}
{{- $tag := required "Set image.tag to the version to install" .Values.image.tag | toString -}}
{{- if eq $tag "latest" }}{{ fail "image.tag must name one version, not latest" }}{{ end -}}
{{ $tag }}
{{- end }}

{{- define "workpulse.backend" -}}
{{ .Values.image.registry }}/backend:{{ include "workpulse.tag" . }}
{{- end }}

{{/* All settings that are not secret, as one map. */}}
{{- define "workpulse.settings" -}}
WP_ENVIRONMENT: {{ .Values.environment }}
WP_RELEASE: {{ include "workpulse.tag" . | quote }}
WP_PUBLIC_WEB_URL: https://{{ required "Set ingress.host" .Values.ingress.host }}
WP_SMTP_STARTTLS: "true"
WP_DATABASE_POOL_SIZE: "5"
WP_DATABASE_MAX_OVERFLOW: "5"
FORWARDED_ALLOW_IPS: {{ join "," (required "Set ingress.trustedProxies" .Values.ingress.trustedProxies) | quote }}
{{- if .Values.caConfigMap }}
SSL_CERT_FILE: /etc/workpulse-ca/ca.crt
AWS_CA_BUNDLE: /etc/workpulse-ca/ca.crt
{{- end }}
{{- end }}

{{- define "workpulse.allSettings" -}}
{{- $all := merge (dict) .Values.settings (include "workpulse.settings" . | fromYaml) -}}
{{- range $name := keys $all | sortAlpha }}
{{ $name }}: {{ get $all $name | toString | quote }}
{{- end }}
{{- end }}

{{/* Hooks run before the ConfigMap exists or changes, so they get the settings directly. */}}
{{- define "workpulse.directSettings" -}}
{{- range $name, $value := include "workpulse.allSettings" . | fromYaml }}
- { name: {{ $name }}, value: {{ $value | quote }} }
{{- end }}
{{- end }}

{{- define "workpulse.podSecurity" -}}
runAsNonRoot: true
runAsUser: {{ . }}
runAsGroup: {{ . }}
fsGroup: {{ . }}
seccompProfile: { type: RuntimeDefault }
{{- end }}

{{- define "workpulse.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
capabilities: { drop: [ALL] }
{{- end }}

{{- define "workpulse.placement" -}}
{{- with .Values.image.pullSecrets }}
imagePullSecrets: {{ toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.nodeSelector }}
nodeSelector: {{ toYaml . | nindent 2 }}
{{- end }}
{{- with .Values.tolerations }}
tolerations: {{ toYaml . | nindent 2 }}
{{- end }}
{{- end }}

{{/* Spreads the pods of one component over nodes and zones. */}}
{{- define "workpulse.spread" -}}
topologySpreadConstraints:
{{- range list "kubernetes.io/hostname" "topology.kubernetes.io/zone" }}
  - topologyKey: {{ . }}
    maxSkew: 1
    whenUnsatisfiable: ScheduleAnyway
    labelSelector:
      matchLabels: {{ include "workpulse.selector" $ | nindent 8 }}
{{- end }}
{{- end }}

{{- define "workpulse.mounts" -}}
- { name: tmp, mountPath: /tmp }
{{- if .Values.caConfigMap }}
- { name: ca, mountPath: /etc/workpulse-ca, readOnly: true }
{{- end }}
{{- end }}

{{- define "workpulse.volumes" -}}
- name: tmp
  emptyDir: {}
{{- if .Values.caConfigMap }}
- name: ca
  configMap: { name: {{ .Values.caConfigMap }} }
{{- end }}
{{- end }}

{{/* Called with (dict "root" $ "name" "worker" "of" .Values.api) */}}
{{- define "workpulse.scaling" -}}
{{- if .of.autoscaling.enabled }}
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: {{ .root.Release.Name }}-{{ .name }}
  labels: {{ include "workpulse.labels" .root | nindent 4 }}
spec:
  scaleTargetRef: { apiVersion: apps/v1, kind: Deployment, name: {{ .root.Release.Name }}-{{ .name }} }
  minReplicas: {{ .of.replicas }}
  maxReplicas: {{ .of.autoscaling.max }}
  metrics:
    - type: Resource
      resource:
        name: cpu
        target: { type: Utilization, averageUtilization: {{ .of.autoscaling.cpu }} }
{{- end }}
{{- if gt (int .of.replicas) 1 }}
---
apiVersion: policy/v1
kind: PodDisruptionBudget
metadata:
  name: {{ .root.Release.Name }}-{{ .name }}
  labels: {{ include "workpulse.labels" .root | nindent 4 }}
spec:
  maxUnavailable: 1
  selector:
    matchLabels: {{ include "workpulse.selector" (list .root .name) | nindent 6 }}
{{- end }}
{{- end }}
