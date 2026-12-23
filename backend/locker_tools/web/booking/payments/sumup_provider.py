import logging
from datetime import datetime
from decimal import Decimal

from sumup import APIError
from sumup.checkouts import CheckoutsResource
from sumup.types import Checkout, CheckoutSuccess

from .payment_result import PaymentResult
from .payment_status import PaymentStatus
from .provider_payment import ProviderPayment
from .provider_unavailable import ProviderUnavailable

logger = logging.getLogger(__name__)
CONFLICT = 409
# FAILED only means the last try was declined: the hosted checkout stays payable.
PAYMENT_STATUS_BY_SUMUP_STATUS = {
    "PENDING": PaymentStatus.OPEN, "FAILED": PaymentStatus.DECLINED, "PAID": PaymentStatus.PAID,
    "EXPIRED": PaymentStatus.CLOSED,
}


class SumUpPaymentProvider:
    """SumUp Hosted Checkout; our reference is the checkout's ``checkout_reference``, which SumUp keeps unique."""

    name = "sumup"

    def __init__(self, checkouts: CheckoutsResource, merchant_code: str) -> None:
        self.checkouts = checkouts
        self.merchant_code = merchant_code

    def start_payment(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str,
    ) -> ProviderPayment:
        try:
            checkout = self.checkouts.create(
                checkout_reference=reference, amount=amount_cents / 100, currency=currency,
                merchant_code=self.merchant_code, description=description, valid_until=valid_until,
                redirect_url=redirect_url, hosted_checkout={"enabled": True},
            )
        # The SDK raises ValueError for an answer it cannot read: malformed JSON or a body off the checkout schema.
        except ValueError as error:
            raise unavailable(f"Starting payment {reference}", error) from error
        except APIError as error:
            if error.status != CONFLICT:
                raise unavailable(f"Starting payment {reference}", error) from error
            # A retry after an unclear answer: SumUp already has the checkout for this reference.
            found = self.find_payment(reference)
            if found is None:
                raise ProviderUnavailable(f"Payment {reference} is reported as started but cannot be found.") from error
            return found
        return provider_payment(checkout)

    def find_payment(self, reference: str) -> ProviderPayment | None:
        try:
            checkouts = self.checkouts.list(checkout_reference=reference)
        except (APIError, ValueError) as error:
            raise unavailable(f"Finding payment {reference}", error) from error
        return provider_payment(checkouts[0]) if checkouts else None

    def payment_result(self, payment_id: str) -> PaymentResult:
        # A 404 for a checkout we created is no proof it is gone, so like any other error it is no definite answer.
        try:
            checkout = self.checkouts.get(payment_id)
        except (APIError, ValueError) as error:
            raise unavailable(f"Reading payment {payment_id}", error) from error
        if checkout.merchant_code != self.merchant_code:
            logger.error("SumUp checkout %s belongs to merchant %s, not %s.", payment_id, checkout.merchant_code, self.merchant_code)
            raise ProviderUnavailable(f"SumUp checkout {payment_id} belongs to another merchant.")
        result = readable_payment_result(checkout)
        if result is None:
            raise ProviderUnavailable(f"SumUp checkout {payment_id} has no readable status, amount or reference.")
        return result


def provider_payment(checkout: Checkout | CheckoutSuccess) -> ProviderPayment:
    if not checkout.id or not checkout.hosted_checkout_url:
        raise ProviderUnavailable(f"SumUp checkout {checkout.id!r} has no hosted payment page.")
    return ProviderPayment(id=checkout.id, pay_url=checkout.hosted_checkout_url)


def readable_payment_result(checkout: Checkout | CheckoutSuccess) -> PaymentResult | None:
    """The checkout as a payment result, or None if it lacks a known status, a whole-cent amount, or its identifiers."""
    status = PAYMENT_STATUS_BY_SUMUP_STATUS.get(checkout.status or "")
    amount_cents = minor_units(checkout.amount)
    if status is None or amount_cents is None:
        return None
    if not (checkout.id and checkout.checkout_reference and checkout.currency):
        return None
    return PaymentResult(
        id=checkout.id, reference=checkout.checkout_reference, status=status, amount_cents=amount_cents,
        currency=checkout.currency,
    )


def minor_units(amount: float | None) -> int | None:
    """SumUp's major-unit amount in cents, or None unless it is a whole number of cents."""
    if amount is None:
        return None
    cents = Decimal(str(amount)) * 100
    return int(cents) if cents == cents.to_integral_value() else None


def unavailable(action: str, error: APIError | ValueError) -> ProviderUnavailable:
    logger.warning("%s failed at SumUp: %s", action, error)
    return ProviderUnavailable(f"{action} failed at SumUp: {error}")
