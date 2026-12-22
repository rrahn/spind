from datetime import UTC, datetime
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from locker_tools.web.booking.payments import (
    CheckoutState,
    CheckoutStatus,
    FakePaymentProvider,
    ProviderCheckout,
    UnknownFakeCheckout,
    payment_provider,
)


class TestFakePaymentProvider:
    def test_checkout_follows_from_the_reference_so_creating_it_again_is_idempotent(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        expected = ProviderCheckout(
            checkout_id="fake-ref-1", checkout_url="https://spind.example.invalid/konto/testzahlung/ref-1",
        )

        created = [
            provider.create_checkout(
                "ref-1", 2000, "EUR", valid_until=datetime(2027, 1, 1, tzinfo=UTC), description="Schließfach",
                redirect_url="https://spind.example.invalid/konto", return_url=None,
            )
            for _ in range(2)
        ]

        assert created == [expected, expected]
        assert provider.find_checkout_by_reference("ref-1") == expected


class TestFakeCheckoutState:
    @staticmethod
    def created(provider: FakePaymentProvider, reference: str) -> ProviderCheckout:
        return provider.create_checkout(
            reference, 2350, "EUR", valid_until=datetime(2027, 1, 1, tzinfo=UTC), description="Schließfach",
            redirect_url="https://spind.example.invalid/konto", return_url=None,
        )

    def test_new_checkout_is_pending_with_the_amount_it_was_created_for(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "state-ref-1")

        assert provider.get_checkout(checkout.checkout_id) == CheckoutState(
            checkout_id=checkout.checkout_id, reference="state-ref-1", status=CheckoutStatus.PENDING,
            amount_cents=2350, currency="EUR",
        )

    def test_settled_outcome_is_seen_by_another_provider_instance(self) -> None:
        checkout = self.created(FakePaymentProvider("https://spind.example.invalid"), "state-ref-2")

        FakePaymentProvider("https://spind.example.invalid").settle(checkout.checkout_id, CheckoutStatus.PAID)

        assert FakePaymentProvider("https://other.example.invalid").get_checkout(checkout.checkout_id).status == CheckoutStatus.PAID

    def test_creating_a_settled_checkout_again_keeps_its_outcome(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "state-ref-3")
        provider.settle(checkout.checkout_id, CheckoutStatus.FAILED)

        self.created(provider, "state-ref-3")

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.FAILED

    def test_forgotten_checkout_reads_as_expired_and_cannot_be_settled(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")

        assert provider.get_checkout("fake-forgotten").status == CheckoutStatus.EXPIRED
        assert provider.get_checkout("fake-forgotten").reference == "forgotten"
        with pytest.raises(UnknownFakeCheckout):
            provider.settle("fake-forgotten", CheckoutStatus.PAID)


class TestPaymentProviderSelection:
    def test_fake_provider_uses_the_frontend_url(self, settings: Any) -> None:
        settings.PAYMENT_PROVIDER = "fake"
        settings.FRONTEND_URL = "https://spind.example.invalid"

        provider = payment_provider()

        assert isinstance(provider, FakePaymentProvider)
        assert provider.frontend_url == "https://spind.example.invalid"

    def test_unknown_provider_is_a_configuration_error(self, settings: Any) -> None:
        settings.PAYMENT_PROVIDER = "sumup"

        with pytest.raises(ImproperlyConfigured):
            payment_provider()
