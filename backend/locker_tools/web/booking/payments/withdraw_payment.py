from uuid import UUID

from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from ..models import Hold, PaymentAttempt, User
from ..models.payment_attempt import OPEN_PAYMENT_STATUSES, open_attempts
from .check_payment import apply, close, resolved
from .checked_payment import CheckedPayment
from .payment_outcome import PaymentOutcome
from .provider import PaymentProvider
from .start_checkout import record_checkout


def withdraw_payment(user: User, hold_id: UUID, provider: PaymentProvider) -> None:
    """Withdraw the open payment of the guardian's hold before it is released.

    409 when the locker got paid meanwhile or the checkout stays payable; raises ``ProviderUnavailable``.
    """
    hold = get_object_or_404(Hold, pk=hold_id, pupil__guardian=user)
    attempt = open_attempts().filter(hold=hold).first()
    if hold.status != Hold.Status.ACTIVE or attempt is None:
        return
    checked = withdraw_attempt(attempt, provider)
    if checked.outcome == PaymentOutcome.BOOKED:
        raise HttpError(409, "Already paid. The locker is booked.")
    if checked.outcome != PaymentOutcome.CLOSED:
        raise HttpError(409, "Payment in progress. The hold cannot be released yet.")


def withdraw_attempt(attempt: PaymentAttempt, provider: PaymentProvider) -> CheckedPayment:
    """Make the attempt's checkout unpayable, then apply what it ended as: paid books, anything else closes.

    An attempt whose checkout was never confirmed is looked up by its reference first; if the provider
    has no checkout for it, nobody can pay it and it closes right away. Raises ``ProviderUnavailable``.
    """
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    checkout_id = attempt.provider_reference
    if checkout_id is None:
        found = provider.find_checkout_by_reference(str(attempt.pk))
        if found is None:
            return close(attempt)
        attempt = record_checkout(attempt, found)
        checkout_id = found.checkout_id
    provider.deactivate_checkout(checkout_id)
    return apply(attempt, checkout_id, provider.get_checkout(checkout_id))
