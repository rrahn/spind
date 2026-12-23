from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from sumup import Sumup

from .provider import PaymentProvider
from .provider_unavailable import ProviderUnavailable
from .sumup_provider import SumUpPaymentProvider

SUMUP_TIMEOUT_SECONDS = 10


def payment_provider() -> PaymentProvider:
    """The provider configured by ``PAYMENT_PROVIDER``; unavailable while its account is not configured."""
    if missing := missing_payment_settings():
        raise ProviderUnavailable(f"Payments need {', '.join(missing)}.")
    client = Sumup(api_key=settings.SUMUP_API_KEY, timeout=SUMUP_TIMEOUT_SECONDS)
    return SumUpPaymentProvider(client.checkouts, settings.SUMUP_MERCHANT_CODE)


def missing_payment_settings() -> list[str]:
    if settings.PAYMENT_PROVIDER != "sumup":
        raise ImproperlyConfigured(f"Unknown PAYMENT_PROVIDER {settings.PAYMENT_PROVIDER!r}.")
    return [name for name in ("SUMUP_API_KEY", "SUMUP_MERCHANT_CODE") if not getattr(settings, name)]


def require_payment_settings() -> None:
    """Refuse to serve without a payment account outside development."""
    if not settings.DEBUG and (missing := missing_payment_settings()):
        raise ImproperlyConfigured(f"Set {', '.join(missing)} to take payments.")
