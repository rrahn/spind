from datetime import datetime

from .checkout import ProviderCheckout


class FakePaymentProvider:
    """Stateless stand-in for local use: the checkout follows from the reference, so creating it is idempotent."""

    name = "fake"

    def __init__(self, frontend_url: str) -> None:
        self.frontend_url = frontend_url

    def create_checkout(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str, return_url: str | None,
    ) -> ProviderCheckout:
        return self.find_checkout_by_reference(reference)

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout:
        return ProviderCheckout(
            checkout_id=f"fake-{reference}", checkout_url=f"{self.frontend_url}/konto/testzahlung/{reference}",
        )
