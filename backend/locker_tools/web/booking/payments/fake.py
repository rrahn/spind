from dataclasses import replace
from datetime import UTC, datetime
from threading import Lock

from .checkout import ProviderCheckout
from .checkout_state import CheckoutState
from .checkout_status import CheckoutStatus
from .closed_fake_checkout import ClosedFakeCheckout

CHECKOUT_PREFIX = "fake-"
CLOSED = (CheckoutStatus.PAID, CheckoutStatus.EXPIRED)

# Stands in for the provider's own records, so it lives in memory only and is lost when the backend restarts.
_checkouts: dict[str, CheckoutState] = {}
_deadlines: dict[str, datetime] = {}
_checkouts_lock = Lock()


def now() -> datetime:
    return datetime.now(UTC)


def current(checkout_id: str) -> CheckoutState | None:
    """The checkout as the provider would report it now; an unpaid one expires at its deadline. Needs the lock."""
    known = _checkouts.get(checkout_id)
    if known is not None and known.status not in CLOSED and _deadlines[checkout_id] <= now():
        known = _checkouts[checkout_id] = replace(known, status=CheckoutStatus.EXPIRED)
    return known


class FakePaymentProvider:
    """Stand-in for local use: the checkout follows from the reference, so creating it is idempotent.

    The test payment page settles a checkout; until then it is pending. Like a provider checkout, it closes
    for good once paid or expired, and expires unpaid at its deadline. A checkout the backend has forgotten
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
            if checkout.checkout_id not in _checkouts:
                _checkouts[checkout.checkout_id] = CheckoutState(
                    checkout_id=checkout.checkout_id, reference=reference, status=CheckoutStatus.PENDING,
                    amount_cents=amount_cents, currency=currency,
                )
                _deadlines[checkout.checkout_id] = valid_until
        return checkout

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout:
        return ProviderCheckout(
            checkout_id=f"{CHECKOUT_PREFIX}{reference}", checkout_url=f"{self.frontend_url}/konto/testzahlung/{reference}",
        )

    def get_checkout(self, checkout_id: str) -> CheckoutState:
        with _checkouts_lock:
            known = current(checkout_id)
        if known is not None:
            return known
        return CheckoutState(
            checkout_id=checkout_id, reference=checkout_id.removeprefix(CHECKOUT_PREFIX), status=CheckoutStatus.EXPIRED,
            amount_cents=0, currency="",
        )

    def settle(self, checkout_id: str, status: CheckoutStatus) -> None:
        """Record what the guardian did on the test payment page; ``ClosedFakeCheckout`` if that can no longer change."""
        with _checkouts_lock:
            known = current(checkout_id)
            if known is None or (known.status in CLOSED and known.status != status):
                raise ClosedFakeCheckout(checkout_id)
            _checkouts[checkout_id] = replace(known, status=status)

    def deactivate_checkout(self, checkout_id: str) -> None:
        with _checkouts_lock:
            known = current(checkout_id)
            if known is not None and known.status not in CLOSED:
                _checkouts[checkout_id] = replace(known, status=CheckoutStatus.EXPIRED)
