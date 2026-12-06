from django.urls import path
from .views import (
    AutoDiagnoseProxyView, AnalyzeIncidentProxyView,
    DraftNotificationProxyView, ParseFieldReportProxyView,
    IncidentFollowUpAssistantView,
    NocCopilotView,
    NocCopilotExecuteView,
)

urlpatterns = [
    path('auto-diagnose/', AutoDiagnoseProxyView.as_view(), name='ai-auto-diagnose'),
    path('analyze-incident/', AnalyzeIncidentProxyView.as_view(), name='ai-analyze-incident'),
    path('draft-notification/', DraftNotificationProxyView.as_view(), name='ai-draft-notification'),
    path('parse-field-report/', ParseFieldReportProxyView.as_view(), name='ai-parse-field-report'),
    path('incident-followup/', IncidentFollowUpAssistantView.as_view(), name='ai-incident-followup'),
    path('copilot/', NocCopilotView.as_view(), name='ai-noc-copilot'),
    path('copilot/execute/', NocCopilotExecuteView.as_view(), name='ai-noc-copilot-execute'),
]
