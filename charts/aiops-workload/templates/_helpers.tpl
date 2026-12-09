{{/* Common labels added to every resource */}}
{{- define "aiops-workload.labels" -}}
app.kubernetes.io/part-of: aiops-workload
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end }}
