from django.urls import path
from .views import (
    AutoDiagnoseProxyView, AnalyzeIncidentProxyView,
    DraftNotificationProxyView, ParseFieldReportProxyView
)

urlpatterns = [
    path('auto-diagnose/', AutoDiagnoseProxyView.as_view(), name='ai-auto-diagnose'),
    path('analyze-incident/', AnalyzeIncidentProxyView.as_view(), name='ai-analyze-incident'),
    path('draft-notification/', DraftNotificationProxyView.as_view(), name='ai-draft-notification'),
    path('parse-field-report/', ParseFieldReportProxyView.as_view(), name='ai-parse-field-report'),
]
