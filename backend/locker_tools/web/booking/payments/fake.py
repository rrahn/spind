from dataclasses import replace
from datetime import datetime
from threading import Lock

from .checkout import ProviderCheckout
from .checkout_state import CheckoutState
from .checkout_status import CheckoutStatus
from .unknown_fake_checkout import UnknownFakeCheckout

CHECKOUT_PREFIX = "fake-"

# Stands in for the provider's own records, so it lives in memory only and is lost when the backend restarts.
_checkouts: dict[str, CheckoutState] = {}
_checkouts_lock = Lock()


class FakePaymentProvider:
    """Stand-in for local use: the checkout follows from the reference, so creating it is idempotent.

    The test payment page settles a checkout; until then it is pending. A checkout the backend has forgotten
    reads as expired, since nobody can pay it any more.
    """

    name = "fake"

    def __init__(self, frontend_url: str) -> None:
        self.frontend_url = frontend_url

    def create_checkout(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str, return_url: str | None,
    ) -> ProviderCheckout:
        checkout = self.find_checkout_by_reference(reference)
        with _checkouts_lock:
            _checkouts.setdefault(checkout.checkout_id, CheckoutState(
                checkout_id=checkout.checkout_id, reference=reference, status=CheckoutStatus.PENDING,
                amount_cents=amount_cents, currency=currency,
            ))
        return checkout

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout:
        return ProviderCheckout(
            checkout_id=f"{CHECKOUT_PREFIX}{reference}", checkout_url=f"{self.frontend_url}/konto/testzahlung/{reference}",
        )

    def get_checkout(self, checkout_id: str) -> CheckoutState:
        with _checkouts_lock:
            known = _checkouts.get(checkout_id)
        if known is not None:
            return known
        return CheckoutState(
            checkout_id=checkout_id, reference=checkout_id.removeprefix(CHECKOUT_PREFIX), status=CheckoutStatus.EXPIRED,
            amount_cents=0, currency="",
        )

    def settle(self, checkout_id: str, status: CheckoutStatus) -> None:
        with _checkouts_lock:
            if checkout_id not in _checkouts:
                raise UnknownFakeCheckout(checkout_id)
            _checkouts[checkout_id] = replace(_checkouts[checkout_id], status=status)
