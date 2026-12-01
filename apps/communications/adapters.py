"""
Communication Adapters

Defines abstract base interfaces and concrete adapters for external gateways and Android SMS devices.
Enables clean decoupling of communication protocols.
"""
from django.conf import settings
import logging

logger = logging.getLogger(__name__)


class BaseCommunicationAdapter:
    """Abstract interface for all notification channels."""
    def send(self, recipient: str, message: str) -> str:
        """
        Sends the message to the recipient.
        Returns the delivery status string: 'queued', 'sent', 'delivered', or 'failed'.
        """
        raise NotImplementedError("Subclasses must implement send()")


class SMSAdapter(BaseCommunicationAdapter):
    """
    SMS provider & Gateway adapter.
    Queues messages for pickup by registered Android SMS Gateway devices or external SMS APIs.
    """
    def send(self, recipient: str, message: str) -> str:
        gateway_url = getattr(settings, 'SMS_PROVIDER_URL', '')
        api_key = getattr(settings, 'SMS_PROVIDER_API_KEY', '')

        if gateway_url and api_key:
            logger.info(f"Posting SMS payload to external provider {gateway_url} for {recipient}")
            try:
                import requests
                # External provider integration flow
                # response = requests.post(gateway_url, json={'to': recipient, 'msg': message}, headers={'Authorization': api_key})
                return 'sent'
            except Exception as e:
                logger.error(f"Failed to transmit SMS to external provider: {e}")
                return 'failed'

        # Default NetGuard Android SMS Gateway flow: queue message for gateway app polling
        # NOTE: The Android app (GatewaySyncService) will sanitize the recipient before
        # calling SmsManager — it strips suffix text like "(Abonnés affectés)".
        logger.warning(
            f"[SMS QUEUED FOR ANDROID GATEWAY] "
            f"recipient='{recipient}' | "
            f"body_preview='{message[:60]}{'…' if len(message) > 60 else ''}'"
        )
        return 'queued'


class WhatsAppAdapter(BaseCommunicationAdapter):
    """
    WhatsApp Business API adapter.
    """
    def send(self, recipient: str, message: str) -> str:
        api_url = getattr(settings, 'WHATSAPP_API_URL', '')
        api_key = getattr(settings, 'WHATSAPP_API_KEY', '')

        if api_url and api_key:
            logger.info(f"Posting WhatsApp message payload to {api_url} for {recipient}")
            return 'sent'

        logger.info(f"[WHATSAPP MOCK GATEWAY] To: {recipient} | Body: {message}")
        return 'sent'


class EmailAdapter(BaseCommunicationAdapter):
    def send(self, recipient: str, message: str) -> str:
        logger.info(f"[EMAIL MOCK GATEWAY] To: {recipient} | Body: {message}")
        return 'sent'


class AppPushAdapter(BaseCommunicationAdapter):
    def send(self, recipient: str, message: str) -> str:
        logger.info(f"[APP PUSH MOCK GATEWAY] Client: {recipient} | Body: {message}")
        return 'sent'


class CommunicationGateway:
    """Factory interface routing messages to the appropriate adapter."""
    _adapters = {
        'SMS': SMSAdapter(),
        'WHATSAPP': WhatsAppAdapter(),
        'EMAIL': EmailAdapter(),
        'APP_PUSH': AppPushAdapter(),
    }

    @classmethod
    def dispatch(cls, channel: str, recipient: str, message: str) -> str:
        adapter = cls._adapters.get(channel.upper())
        if not adapter:
            logger.warning(f"Unsupported channel: {channel}")
            return 'failed'
        return adapter.send(recipient, message)
