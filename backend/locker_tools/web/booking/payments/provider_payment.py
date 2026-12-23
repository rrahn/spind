from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPayment:
    """A payment as the provider knows it: its id there and the page where the guardian pays."""

    id: str
    pay_url: str
