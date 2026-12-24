import logging
from collections.abc import Callable
from functools import partial
from uuid import UUID

from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404

from ..code_provisioning import provision_code
from ..models import Booking, Hold, LockerCodeChangeStatus, PaymentAttempt, Pupil, SchoolYear, User
from ..models.payment_attempt import OPEN_PAYMENT_STATUSES
from ..services import database_now
from .checked_payment import CheckedPayment
from .payment_outcome import PaymentOutcome
from .payment_result import PaymentResult
from .payment_status import PaymentStatus
from .provider import PaymentProvider

logger = logging.getLogger(__name__)


def check_payment(user: User, attempt_id: UUID, provider: Callable[[], PaymentProvider]) -> CheckedPayment:
    """Ask the provider about the guardian's payment attempt and apply a definite outcome.

    ``provider`` is resolved only when the provider must be asked, so answers from the database need no payment
    account. Raises ``ProviderUnavailable`` when the provider gives no answer; nothing changes then.
    """
    attempt = get_object_or_404(PaymentAttempt, pk=attempt_id, hold__pupil__guardian=user)
    return check_attempt(attempt, provider)


def check_attempt(attempt: PaymentAttempt, provider: Callable[[], PaymentProvider]) -> CheckedPayment:
    """The provider is asked outside any transaction, so no row stays locked while waiting for it."""
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    if attempt.provider_reference is None:
        return abandon(attempt)
    return apply(attempt, attempt.provider_reference, provider().payment_result(attempt.provider_reference))


def apply(attempt: PaymentAttempt, payment_id: str, result: PaymentResult) -> CheckedPayment:
    """Apply the provider's answer about ``payment_id``; an answer about any other payment changes nothing."""
    if (result.id, result.reference) != (payment_id, str(attempt.pk)):
        logger.error(
            "Provider answered about payment %s (reference %s) instead of %s for payment attempt %s; nothing changed.",
            result.id, result.reference, payment_id, attempt.pk,
        )
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    if result.status == PaymentStatus.PAID:
        return confirm(attempt, result)
    if result.status == PaymentStatus.CLOSED:
        return close(attempt)
    # Another check may have resolved the attempt while the provider was asked; what it stored wins.
    attempt.refresh_from_db()
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    if result.status == PaymentStatus.DECLINED:
        return CheckedPayment(attempt, PaymentOutcome.FAILED)
    return CheckedPayment(attempt, PaymentOutcome.PENDING)


def resolved(attempt: PaymentAttempt) -> CheckedPayment:
    if attempt.status == PaymentAttempt.Status.SUCCEEDED:
        return CheckedPayment(attempt, PaymentOutcome.BOOKED, Booking.objects.get(hold_id=attempt.hold_id))
    return CheckedPayment(attempt, PaymentOutcome.CLOSED)


@transaction.atomic
def confirm(attempt: PaymentAttempt, result: PaymentResult) -> CheckedPayment:
    """Book the paid locker: the attempt succeeds, the hold is consumed and the booking confirmed, all or nothing.

    A paid payment that cannot become this booking is a defect, never a business case: the hold reserves the
    locker and the pupil exclusively. It is logged and left open, so the next check retries it.
    """
    if (result.amount_cents, result.currency) != (attempt.amount_cents, attempt.currency):
        logger.error(
            "Paid payment %s does not match payment attempt %s (%s %s instead of %s %s); no booking.",
            result.id, attempt.pk, result.amount_cents, result.currency, attempt.amount_cents, attempt.currency,
        )
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    # Same lock order as holding a locker: the school year, then the pupil the booking refers to, then the hold.
    # Locking the hold first would wait for the pupil while holding it, deadlocking with a hold in the next year.
    hold = Hold.objects.select_related("slot").get(pk=attempt.hold_id)
    SchoolYear.objects.select_for_update(no_key=True).get(pk=hold.school_year_id)
    Pupil.objects.select_for_update().get(pk=hold.pupil_id)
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
    # Only the check that creates the booking gets here, so each booking advances its lock code once.
    LockerCodeChangeStatus.objects.update_or_create(
        locker_id=hold.slot.locker_id,
        defaults={"status": LockerCodeChangeStatus.Status.PENDING, "error_message": "", "started_at": database_now()},
    )
    transaction.on_commit(partial(provision_code, hold.slot.locker_id), robust=True)
    return CheckedPayment(attempt, PaymentOutcome.BOOKED, booking)


@transaction.atomic
def close(attempt: PaymentAttempt) -> CheckedPayment:
    """The payment can no longer be paid: the attempt fails and its hold ends, freeing the locker."""
    attempt, hold = lock(attempt)
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    return end(attempt, hold)


@transaction.atomic
def abandon(attempt: PaymentAttempt) -> CheckedPayment:
    """Nobody got this attempt's payment link, so nobody can pay it: past the hold deadline it closes."""
    attempt, hold = lock(attempt)
    if attempt.status not in OPEN_PAYMENT_STATUSES:
        return resolved(attempt)
    if attempt.provider_reference is not None or hold.expires_at > database_now():
        return CheckedPayment(attempt, PaymentOutcome.PENDING)
    return end(attempt, hold)


def lock(attempt: PaymentAttempt) -> tuple[PaymentAttempt, Hold]:
    """Same lock order as holding and releasing: the school year, then the hold, then the attempt."""
    hold = Hold.objects.get(pk=attempt.hold_id)
    SchoolYear.objects.select_for_update(no_key=True).get(pk=hold.school_year_id)
    hold = Hold.objects.select_for_update().get(pk=hold.pk)
    return PaymentAttempt.objects.select_for_update().get(pk=attempt.pk), hold


def end(attempt: PaymentAttempt, hold: Hold) -> CheckedPayment:
    attempt.status = PaymentAttempt.Status.FAILED
    attempt.save(update_fields=["status"])
    if hold.status == Hold.Status.ACTIVE:
        hold.status = Hold.Status.EXPIRED if hold.expires_at <= database_now() else Hold.Status.RELEASED
        hold.save(update_fields=["status"])
    return CheckedPayment(attempt, PaymentOutcome.CLOSED)
