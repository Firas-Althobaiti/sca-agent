{{/* Expand the chart name */}}
{{- define "sca-agent.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Release-scoped resource name: <release>[-api|-worker|-config|-secret] */}}
{{- define "sca-agent.fullname" -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Chart labels */}}
{{- define "sca-agent.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/name: {{ include "sca-agent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* Selector labels shared by Deployment pods and Service */}}
{{- define "sca-agent.selectorLabels" -}}
app.kubernetes.io/name: {{ include "sca-agent.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}
