from enum import StrEnum


class CheckoutStatus(StrEnum):
    """What the provider reports about a hosted checkout. Only ``EXPIRED`` means it can no longer be paid."""

    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"
    EXPIRED = "expired"
