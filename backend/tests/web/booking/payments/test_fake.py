from datetime import UTC, datetime
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from locker_tools.web.booking.payments import FakePaymentProvider, ProviderCheckout, payment_provider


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
