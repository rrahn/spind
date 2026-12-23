from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from django.core.exceptions import ImproperlyConfigured

from locker_tools.web.booking.payments import (
    CheckoutState,
    CheckoutStatus,
    ClosedFakeCheckout,
    FakePaymentProvider,
    ProviderCheckout,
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
            reference, 2350, "EUR", valid_until=datetime.now(UTC) + timedelta(hours=1), description="Schließfach",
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
        with pytest.raises(ClosedFakeCheckout):
            provider.settle("fake-forgotten", CheckoutStatus.PAID)



class TestFakeCheckoutClosing:
    """Like a provider checkout, a fake one closes for good once paid or expired, and expires at its deadline."""

    @staticmethod
    def created(provider: FakePaymentProvider, reference: str, valid_for: timedelta = timedelta(hours=1)) -> ProviderCheckout:
        return provider.create_checkout(
            reference, 2350, "EUR", valid_until=datetime.now(UTC) + valid_for, description="Schließfach",
            redirect_url="https://spind.example.invalid/konto", return_url=None,
        )

    def test_failed_checkout_can_still_be_paid(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "closing-1")
        provider.settle(checkout.checkout_id, CheckoutStatus.FAILED)

        provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.PAID

    @pytest.mark.parametrize(("first", "then"), [
        (CheckoutStatus.PAID, CheckoutStatus.EXPIRED),
        (CheckoutStatus.PAID, CheckoutStatus.FAILED),
        (CheckoutStatus.EXPIRED, CheckoutStatus.PAID),
    ])
    def test_closed_checkout_keeps_its_outcome(self, first: CheckoutStatus, then: CheckoutStatus) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, f"closing-{first}-{then}")
        provider.settle(checkout.checkout_id, first)

        with pytest.raises(ClosedFakeCheckout):
            provider.settle(checkout.checkout_id, then)

        assert provider.get_checkout(checkout.checkout_id).status == first

    def test_repeating_the_outcome_is_harmless(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "closing-repeat")
        provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

        provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.PAID

    def test_unpaid_checkout_expires_at_its_deadline_and_cannot_be_paid_after_it(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "closing-late", valid_for=-timedelta(seconds=1))

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.EXPIRED
        with pytest.raises(ClosedFakeCheckout):
            provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

    def test_payment_before_the_deadline_stays_paid_after_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "closing-in-time", valid_for=timedelta(seconds=30))
        provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

        monkeypatch.setattr("locker_tools.web.booking.payments.fake.now", lambda: datetime.now(UTC) + timedelta(minutes=1))

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.PAID

class TestFakeCheckoutDeactivation:
    @staticmethod
    def created(provider: FakePaymentProvider, reference: str) -> ProviderCheckout:
        return TestFakeCheckoutState.created(provider, reference)

    @pytest.mark.parametrize("status", [CheckoutStatus.PENDING, CheckoutStatus.FAILED])
    def test_unpaid_checkout_expires(self, status: CheckoutStatus) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, f"deactivate-{status}")
        provider.settle(checkout.checkout_id, status)

        provider.deactivate_checkout(checkout.checkout_id)

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.EXPIRED

    def test_paid_checkout_stays_paid(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")
        checkout = self.created(provider, "deactivate-paid")
        provider.settle(checkout.checkout_id, CheckoutStatus.PAID)

        provider.deactivate_checkout(checkout.checkout_id)

        assert provider.get_checkout(checkout.checkout_id).status == CheckoutStatus.PAID

    def test_forgotten_checkout_can_be_deactivated(self) -> None:
        provider = FakePaymentProvider("https://spind.example.invalid")

        provider.deactivate_checkout("fake-deactivate-forgotten")

        assert provider.get_checkout("fake-deactivate-forgotten").status == CheckoutStatus.EXPIRED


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
