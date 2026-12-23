import logging
from datetime import datetime

from sumup import APIError
from sumup.checkouts import CheckoutsResource
from sumup.types import Checkout, CheckoutSuccess

from .provider_payment import ProviderPayment
from .provider_unavailable import ProviderUnavailable

logger = logging.getLogger(__name__)
CONFLICT = 409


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


def provider_payment(checkout: Checkout | CheckoutSuccess) -> ProviderPayment:
    if not checkout.id or not checkout.hosted_checkout_url:
        raise ProviderUnavailable(f"SumUp checkout {checkout.id!r} has no hosted payment page.")
    return ProviderPayment(id=checkout.id, pay_url=checkout.hosted_checkout_url)


def unavailable(action: str, error: APIError | ValueError) -> ProviderUnavailable:
    logger.warning("%s failed at SumUp: %s", action, error)
    return ProviderUnavailable(f"{action} failed at SumUp: {error}")
