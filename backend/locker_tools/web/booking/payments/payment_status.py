from enum import StrEnum


class PaymentStatus(StrEnum):
    """What the provider reports about a payment. Only ``CLOSED`` means it can no longer be paid."""

    OPEN = "open"
    PAID = "paid"
    DECLINED = "declined"  # the last try was declined; the same payment can still be paid
    CLOSED = "closed"
