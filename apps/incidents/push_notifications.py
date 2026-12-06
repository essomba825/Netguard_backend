import json
import logging
import base64

from django.conf import settings
from cryptography.hazmat.primitives import serialization
from pywebpush import WebPushException, webpush

from .models import PushSubscription

logger = logging.getLogger(__name__)


def send_admin_push(title, body, data=None):
    private_key = getattr(settings, 'WEB_PUSH_VAPID_PRIVATE_KEY', '')
    public_key = getattr(settings, 'WEB_PUSH_VAPID_PUBLIC_KEY', '')
    if not private_key or not public_key:
        logger.warning('Web Push skipped: VAPID keys are not configured.')
        return 0

    payload = json.dumps({
        'title': title,
        'body': body,
        'icon': '/netguard-icon.png',
        'badge': '/netguard-badge.png',
        'data': data or {},
    })
    sent = 0
    vapid_claims = {'sub': getattr(settings, 'WEB_PUSH_VAPID_CLAIMS', 'mailto:admin@netguard.local')}

    for subscription in PushSubscription.objects.select_related('user').all():
        if not subscription.user.is_active or subscription.user.role not in ('ADMIN', 'OPERATOR'):
            continue
        try:
            vapid_private_key = private_key
            if private_key.startswith('BASE64_P256DER:'):
                der = base64.b64decode(private_key.split(':', 1)[1])
                from cryptography.hazmat.primitives.serialization import load_der_private_key
                key = load_der_private_key(der, password=None)
                vapid_private_key = key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            webpush(
                subscription_info={
                    'endpoint': subscription.endpoint,
                    'keys': {
                        'p256dh': subscription.p256dh,
                        'auth': subscription.auth,
                    },
                },
                data=payload,
                vapid_private_key=vapid_private_key,
                vapid_claims=vapid_claims,
            )
            sent += 1
        except WebPushException as exc:
            logger.warning('Web Push delivery failed for %s: %s', subscription.user.email, exc)
            if exc.response is not None and exc.response.status_code in (404, 410):
                subscription.delete()
        except Exception as exc:
            logger.warning('Unexpected Web Push delivery failure: %s', exc)
    return sent
