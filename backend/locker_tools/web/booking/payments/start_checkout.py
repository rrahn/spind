from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from ..models import Hold, PaymentAttempt, SchoolYear, User
from ..models.payment_attempt import open_attempts
from ..services import database_now
from .provider import PaymentProvider
from .provider_payment import ProviderPayment
from .provider_unavailable import ProviderUnavailable


def start_checkout(user: User, hold_id: UUID, provider: PaymentProvider) -> tuple[PaymentAttempt, Hold]:
    """Give the guardian's active hold one open payment attempt with a provider checkout.

    The attempt id is the provider reference, so a retry after an unclear outcome finds the same checkout
    instead of creating a second one. The provider is called outside any transaction to hold no row lock.
    Raises ``ProviderUnavailable`` when the provider gives no definite answer; the attempt is then unknown.
    """
    attempt, hold = open_attempt(user, hold_id, provider.name)
    if attempt.status == PaymentAttempt.Status.PENDING:
        return attempt, hold
    reference = str(attempt.pk)
    try:
        payment = provider.start_payment(
            reference, attempt.amount_cents, attempt.currency, valid_until=hold.expires_at,
            description=f"Schließfach {hold.school_year.label}", redirect_url=f"{settings.FRONTEND_URL}/konto/zahlung/{attempt.pk}",
        )
    except ProviderUnavailable:
        PaymentAttempt.objects.filter(pk=attempt.pk, status=PaymentAttempt.Status.CREATED).update(
            status=PaymentAttempt.Status.UNKNOWN,
        )
        raise
    recorded = record_checkout(attempt, payment)
    if recorded.status != PaymentAttempt.Status.PENDING:
        # The deadline passed while the provider answered and the attempt was closed; its link must not be handed out.
        raise HttpError(409, "This hold has expired. Choose a locker again.")
    return recorded, hold


@transaction.atomic
def open_attempt(user: User, hold_id: UUID, provider_name: str) -> tuple[PaymentAttempt, Hold]:
    hold = get_object_or_404(Hold, pk=hold_id, pupil__guardian=user)
    # Same lock order as acquiring and releasing a hold: the school year, then the hold.
    year = SchoolYear.objects.select_for_update(no_key=True).get(pk=hold.school_year_id)
    hold = Hold.objects.select_for_update().get(pk=hold.pk)
    if hold.status != Hold.Status.ACTIVE:
        raise HttpError(409, "This hold is no longer active. Choose a locker again.")
    if hold.expires_at <= database_now():
        raise HttpError(409, "This hold has expired. Choose a locker again.")
    attempt = open_attempts().filter(hold=hold).first()
    if attempt is None:
        attempt = PaymentAttempt.objects.create(
            hold=hold, provider=provider_name, amount_cents=year.price_cents, currency=year.currency,
        )
    return attempt, hold


@transaction.atomic
def record_checkout(attempt: PaymentAttempt, payment: ProviderPayment) -> PaymentAttempt:
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.status in (PaymentAttempt.Status.CREATED, PaymentAttempt.Status.UNKNOWN):
        attempt.provider_reference = payment.id
        attempt.checkout_url = payment.pay_url
        attempt.status = PaymentAttempt.Status.PENDING
        attempt.save(update_fields=["provider_reference", "checkout_url", "status"])
    return attempt
