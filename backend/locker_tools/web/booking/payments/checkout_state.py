from dataclasses import dataclass

from .checkout_status import CheckoutStatus


@dataclass(frozen=True)
class CheckoutState:
    """A hosted checkout as the provider reports it when asked, the only source for whether it was paid."""

    checkout_id: str
    reference: str
    status: CheckoutStatus
    amount_cents: int
    currency: str
