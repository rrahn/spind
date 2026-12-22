import logging
from uuid import UUID

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from ..models import Booking, Hold, PaymentAttempt, SchoolYear, User
from ..models.payment_attempt import OPEN_PAYMENT_STATUSES
from ..services import database_now
from .checked_payment import CheckedPayment
from .checkout_state import CheckoutState
from .checkout_status import CheckoutStatus
from .payment_outcome import PaymentOutcome
from .provider import PaymentProvider

logger = logging.getLogger(__name__)


def check_payment(user: User, attempt_id: UUID, provider: PaymentProvider) -> CheckedPayment:
    """Ask the provider about the guardian's payment attempt and apply a definite outcome.

    Raises ``ProviderUnavailable`` when the provider gives no answer; nothing changes then.
    """
    attempt = get_object_or_404(PaymentAttempt, pk=attempt_id, hold__pupil__guardian=user)
    return check_attempt(attempt, provider)


def check_attempt(attempt: PaymentAttempt, provider: PaymentProvider) -> CheckedPayment:
    """The provider is asked outside any transaction, so no row stays locked while waiting for it."""
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    if attempt.provider_reference is None:
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    return apply(attempt, attempt.provider_reference, provider.get_checkout(attempt.provider_reference))


def apply(attempt: PaymentAttempt, checkout_id: str, state: CheckoutState) -> CheckedPayment:
    """Apply the provider's answer about ``checkout_id``; an answer about any other checkout changes nothing."""
    if (state.checkout_id, state.reference) != (checkout_id, str(attempt.pk)):
        logger.error(
            "Provider answered about checkout %s (reference %s) instead of %s for payment attempt %s; nothing changed.",
            state.checkout_id, state.reference, checkout_id, attempt.pk,
        )
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    if state.status == CheckoutStatus.PAID:
        return confirm(attempt, state)
    if state.status == CheckoutStatus.EXPIRED:
        return close(attempt)
    if state.status == CheckoutStatus.FAILED:
        return CheckedPayment(attempt, PaymentOutcome.FAILED)
    return CheckedPayment(attempt, PaymentOutcome.PENDING)


def resolved(attempt: PaymentAttempt) -> CheckedPayment:
    if attempt.status == PaymentAttempt.Status.SUCCEEDED:
        return CheckedPayment(attempt, PaymentOutcome.BOOKED, Booking.objects.get(hold_id=attempt.hold_id))
    return CheckedPayment(attempt, PaymentOutcome.CLOSED)


@transaction.atomic
def confirm(attempt: PaymentAttempt, state: CheckoutState) -> CheckedPayment:
    """Book the paid locker: the attempt succeeds, the hold is consumed and the booking confirmed, all or nothing.

    A paid checkout that cannot become this booking is a defect, never a business case: the hold reserves the
    locker and the pupil exclusively. It is logged and left open, so the next check retries it.
    """
    if (state.amount_cents, state.currency) != (attempt.amount_cents, attempt.currency):
        logger.error(
            "Paid checkout %s does not match payment attempt %s (%s %s instead of %s %s); no booking.",
            state.checkout_id, attempt.pk, state.amount_cents, state.currency, attempt.amount_cents, attempt.currency,
        )
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    # Same lock order as holding, releasing and starting a checkout: the school year, then the hold.
    hold = Hold.objects.select_related("slot").get(pk=attempt.hold_id)
    SchoolYear.objects.select_for_update(no_key=True).get(pk=hold.school_year_id)
    hold = Hold.objects.select_for_update().select_related("slot").get(pk=hold.pk)
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    if hold.status != Hold.Status.ACTIVE:
        logger.error("Payment attempt %s was paid, but its hold %s is %s; no booking.", attempt.pk, hold.pk, hold.status)
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    try:
        with transaction.atomic():
            booking = Booking.objects.create(
                slot=hold.slot, pupil_id=hold.pupil_id, school_year_id=hold.school_year_id, class_label=hold.class_label,
                hold=hold, status=Booking.Status.CONFIRMED, amount_cents=attempt.amount_cents, currency=attempt.currency,
            )
    except IntegrityError:
        logger.exception("Payment attempt %s was paid, but its booking breaks a booking rule; no booking.", attempt.pk)
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    attempt.status = PaymentAttempt.Status.SUCCEEDED
    attempt.save(update_fields=["status"])
    hold.status = Hold.Status.CONSUMED
    hold.save(update_fields=["status"])
    return CheckedPayment(attempt, PaymentOutcome.BOOKED, booking)


@transaction.atomic
def close(attempt: PaymentAttempt) -> CheckedPayment:
    """The checkout can no longer be paid: the attempt fails and its hold ends, freeing the locker."""
    hold = Hold.objects.get(pk=attempt.hold_id)
    SchoolYear.objects.select_for_update(no_key=True).get(pk=hold.school_year_id)
    hold = Hold.objects.select_for_update().get(pk=hold.pk)
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    attempt.status = PaymentAttempt.Status.FAILED
    attempt.save(update_fields=["status"])
    if hold.status == Hold.Status.ACTIVE:
        hold.status = Hold.Status.EXPIRED if hold.expires_at <= database_now() else Hold.Status.RELEASED
        hold.save(update_fields=["status"])
    return CheckedPayment(attempt, PaymentOutcome.CLOSED)
