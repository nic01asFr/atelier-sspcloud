{{/* Noms fixes : un seul service de diffusion par espace, et l'Atelier le cherche sous ce nom. */}}
{{- define "diffusion.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "diffusion.selecteur" -}}
app.kubernetes.io/name: atelier-diffusion
{{- end }}

{{- define "diffusion.selecteurPorte" -}}
app.kubernetes.io/name: atelier-porte
{{- end }}

{{- define "diffusion.pod" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  fsGroup: 10001
  seccompProfile:
    type: RuntimeDefault
{{- end }}

{{- define "diffusion.conteneur" -}}
image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
imagePullPolicy: {{ .Values.image.pullPolicy }}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: ["ALL"]
volumeMounts:
  - name: tmp
    mountPath: /tmp
  - name: donnees
    mountPath: /donnees
resources:
  requests:
    cpu: 50m
    memory: 128Mi
  limits:
    cpu: "1"
    memory: 512Mi
{{- end }}
