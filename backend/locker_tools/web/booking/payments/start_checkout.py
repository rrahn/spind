from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from ..models import Hold, PaymentAttempt, SchoolYear, User
from ..models.payment_attempt import open_attempts
from ..services import database_now
from .checkout import ProviderCheckout
from .duplicate_checkout import DuplicateCheckout
from .provider import PaymentProvider
from .provider_unavailable import ProviderUnavailable


def start_checkout(user: User, hold_id: UUID, provider: PaymentProvider) -> tuple[PaymentAttempt, Hold]:
    """Give the guardian's active hold one open payment attempt with a provider checkout.

    The attempt id is the provider reference, so a retry after an unclear outcome finds the same checkout
    instead of creating a second one. The provider is called outside any transaction to hold no row lock.
    """
    attempt, hold = open_attempt(user, hold_id, provider.name)
    if attempt.status == PaymentAttempt.Status.PENDING:
        return attempt, hold
    reference = str(attempt.pk)
    try:
        try:
            checkout = provider.create_checkout(
                reference, attempt.amount_cents, attempt.currency, valid_until=hold.expires_at,
                description=f"Schließfach {hold.school_year.label}", redirect_url=f"{settings.FRONTEND_URL}/konto",
                return_url=None,
            )
        except DuplicateCheckout:
            found = provider.find_checkout_by_reference(reference)
            if found is None:
                raise ProviderUnavailable(f"Checkout {reference} is reported as duplicate but cannot be found.") from None
            checkout = found
    except ProviderUnavailable:
        PaymentAttempt.objects.filter(pk=attempt.pk, status=PaymentAttempt.Status.CREATED).update(
            status=PaymentAttempt.Status.UNKNOWN,
        )
        raise HttpError(503, "The payment service is not available right now. Please try again in a moment.") from None
    return record_checkout(attempt, checkout), hold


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
def record_checkout(attempt: PaymentAttempt, checkout: ProviderCheckout) -> PaymentAttempt:
    attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt.pk)
    if attempt.status in (PaymentAttempt.Status.CREATED, PaymentAttempt.Status.UNKNOWN):
        attempt.provider_reference = checkout.checkout_id
        attempt.checkout_url = checkout.checkout_url
        attempt.status = PaymentAttempt.Status.PENDING
        attempt.save(update_fields=["provider_reference", "checkout_url", "status"])
    return attempt
