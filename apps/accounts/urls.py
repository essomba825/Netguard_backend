from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import RegisterCustomerView, LoginView, MeView, GoogleLoginView

urlpatterns = [
    path('register-customer/', RegisterCustomerView.as_view(), name='register-customer'),
    path('login/', LoginView.as_view(), name='login'),
    path('google/', GoogleLoginView.as_view(), name='google-login'),
    path('refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('me/', MeView.as_view(), name='me'),
]
