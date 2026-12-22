from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderCheckout:
    """A hosted checkout as the payment provider knows it."""

    checkout_id: str
    checkout_url: str
