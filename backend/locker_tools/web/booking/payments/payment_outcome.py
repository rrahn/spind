from enum import StrEnum


class PaymentOutcome(StrEnum):
    """What checking a payment attempt means for the guardian."""

    BOOKED = "booked"
    PENDING = "pending"
    FAILED = "failed"  # this try failed; the same checkout can be paid again before the hold ends
    CLOSED = "closed"  # the checkout can no longer be paid and the hold has ended
