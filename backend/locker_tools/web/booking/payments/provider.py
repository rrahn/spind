from datetime import datetime
from typing import Protocol

from .checkout import ProviderCheckout
from .checkout_state import CheckoutState


class PaymentProvider(Protocol):
    """Port to a hosted-checkout payment provider.

    Implementations raise ``DuplicateCheckout`` when the reference is already taken and
    ``ProviderUnavailable`` on timeouts, transport errors or other ambiguous failures.
    ``deactivate_checkout`` returns once the checkout can no longer be paid, also when it was
    paid already; ``get_checkout`` tells which.
    """

    name: str

    def create_checkout(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str, return_url: str | None,
    ) -> ProviderCheckout: ...

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout | None: ...

    def get_checkout(self, checkout_id: str) -> CheckoutState: ...

    def deactivate_checkout(self, checkout_id: str) -> None: ...
