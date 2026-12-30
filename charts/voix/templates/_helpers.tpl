{{/* Noms fixes : un seul service voix par espace, et l'Atelier le cherche sous ce nom. */}}
{{- define "voix.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "voix.selecteur" -}}
app.kubernetes.io/name: atelier-voix
{{- end }}
