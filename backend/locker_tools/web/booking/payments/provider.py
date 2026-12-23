from datetime import datetime
from typing import Protocol

from .payment_result import PaymentResult
from .provider_payment import ProviderPayment


class PaymentProvider(Protocol):
    """Port to a hosted payment provider.

    Implementations raise ``ProviderUnavailable`` on timeouts, transport errors or any other answer that does not
    say for sure what the provider holds for a reference.
    """

    name: str

    def start_payment(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str,
    ) -> ProviderPayment:
        """Start the payment for ``reference``, or return the one already started for it."""
        ...

    def find_payment(self, reference: str) -> ProviderPayment | None: ...

    def payment_result(self, payment_id: str) -> PaymentResult: ...
