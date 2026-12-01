from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth import authenticate
from .models import User, UserRole


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            'id', 'email', 'full_name', 'role', 'phone_number',
            'region', 'vehicle_reg', 'vehicle_model', 'toolkit_id',
            'has_completed_onboarding', 'created_at'
        ]
        read_only_fields = ['id', 'created_at']


class RegisterCustomerSerializer(serializers.Serializer):
    """
    Used by the Android app to register a new customer account.
    Maps to: POST /api/v1/auth/register-customer/
    """
    client_code = serializers.CharField(max_length=100)
    client_name = serializers.CharField(max_length=200)
    city = serializers.CharField(max_length=100)
    neighborhood = serializers.CharField(max_length=100)
    phone = serializers.CharField(max_length=30)
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    device_model = serializers.CharField(max_length=200, required=False, default='Android App')
    monitored_wifi_ssids = serializers.ListField(
        child=serializers.CharField(max_length=100),
        required=False,
        default=list
    )

    def validate_client_code(self, value):
        # client_code is used as a stable identifier from the Android app
        return value.strip().upper()


class LoginSerializer(serializers.Serializer):
    """
    Standard email/password login for web apps (Admin NOC, Technician App).
    """
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = authenticate(email=data['email'], password=data['password'])
        if not user:
            raise serializers.ValidationError('Invalid credentials.')
        if not user.is_active:
            raise serializers.ValidationError('Account is disabled.')
        data['user'] = user
        return data


class TokenResponseSerializer(serializers.Serializer):
    """
    Serializer for the token response returned after successful login.
    """
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = UserSerializer()
