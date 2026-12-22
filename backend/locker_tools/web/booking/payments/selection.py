from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .fake import FakePaymentProvider
from .provider import PaymentProvider


def payment_provider() -> PaymentProvider:
    """The provider configured by ``PAYMENT_PROVIDER``."""
    if settings.PAYMENT_PROVIDER == "fake":
        return FakePaymentProvider(settings.FRONTEND_URL)
    raise ImproperlyConfigured(f"Unknown PAYMENT_PROVIDER {settings.PAYMENT_PROVIDER!r}.")
