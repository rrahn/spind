from dataclasses import dataclass

from ..models import Booking, PaymentAttempt
from .payment_outcome import PaymentOutcome


@dataclass(frozen=True)
class CheckedPayment:
    attempt: PaymentAttempt
    outcome: PaymentOutcome
    booking: Booking | None = None
