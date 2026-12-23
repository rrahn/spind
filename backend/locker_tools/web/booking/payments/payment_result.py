from dataclasses import dataclass

from .payment_status import PaymentStatus


@dataclass(frozen=True)
class PaymentResult:
    """A payment as the provider reports it when asked, the only source for whether it was paid."""

    id: str
    reference: str
    status: PaymentStatus
    amount_cents: int
    currency: str
