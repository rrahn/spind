import json
from dataclasses import replace
from datetime import timedelta
from io import StringIO
from typing import Any

import pytest
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import Booking, Hold, Pupil, User
from locker_tools.web.booking.models.payment_attempt import PaymentAttempt
from locker_tools.web.booking.payments import CheckoutState, CheckoutStatus, ProviderCheckout, ProviderUnavailable

pytestmark = pytest.mark.django_db


class ScriptedCheckouts:
    """Provider whose checkouts the test scripts; deactivating expires an unpaid one unless told otherwise."""

    name = "scripted"

    def __init__(self) -> None:
        self.states: dict[str, CheckoutState] = {}
        self.by_reference: dict[str, ProviderCheckout] = {}
        self.unavailable = False
        self.ignores_deactivation = False
        self.calls: list[str] = []

    def answer(self) -> None:
        if self.unavailable:
            raise ProviderUnavailable("scripted outage")

    def get_checkout(self, checkout_id: str) -> CheckoutState:
        self.calls.append(f"get {checkout_id}")
        self.answer()
        return self.states[checkout_id]

    def deactivate_checkout(self, checkout_id: str) -> None:
        self.calls.append(f"deactivate {checkout_id}")
        self.answer()
        current = self.states.get(checkout_id)
        if current is not None and current.status != CheckoutStatus.PAID and not self.ignores_deactivation:
            self.states[checkout_id] = replace(current, status=CheckoutStatus.EXPIRED)

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout | None:
        self.calls.append(f"find {reference}")
        self.answer()
        return self.by_reference.get(reference)

    def create_checkout(self, *args: Any, **kwargs: Any) -> ProviderCheckout:
        raise AssertionError("Resolving a payment must not create a checkout.")


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> ScriptedCheckouts:
    scripted = ScriptedCheckouts()
    monkeypatch.setattr("locker_tools.web.api.payment_provider", lambda: scripted)
    monkeypatch.setattr("locker_tools.web.booking.management.commands.reconcile_payments.payment_provider", lambda: scripted)
    return scripted


def post(client: Client, path: str, data: dict[str, Any] | None = None) -> Any:
    return client.post(path, data=json.dumps(data or {}), content_type="application/json")


def release(client: Client, hold: Hold) -> Any:
    return post(client, f"/api/v1/holds/{hold.pk}/release")


def guardian_client(user: User) -> Client:
    result = Client()
    result.force_login(user)
    return result


def open_attempt(provider: ScriptedCheckouts, hold: Hold, status: CheckoutStatus = CheckoutStatus.PENDING) -> PaymentAttempt:
    attempt = PaymentAttempt.objects.create(
        hold=hold, provider=provider.name, amount_cents=2000, currency="EUR", status="pending",
        checkout_url="https://pay.example.invalid/1",
    )
    attempt.provider_reference = f"checkout-{attempt.pk}"
    attempt.save(update_fields=["provider_reference"])
    provider.states[attempt.provider_reference] = CheckoutState(
        checkout_id=attempt.provider_reference, reference=str(attempt.pk), status=status, amount_cents=2000, currency="EUR",
    )
    return attempt


def past_deadline(hold: Hold) -> None:
    Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))


@pytest.fixture
def hold(client: Client, inventory: dict[str, Any]) -> Hold:
    response = post(client, "/api/v1/holds", {"pupil_id": str(inventory["pupil"].pk), "locker_id": str(inventory["locker"].pk)})
    assert response.status_code == 200
    return Hold.objects.get(pk=response.json()["id"])


@pytest.fixture
def other_pupil(inventory: dict[str, Any], other_guardian: User) -> Pupil:
    return Pupil.objects.create(
        guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
        current_class=inventory["group"],
    )


class TestReleaseWithOpenPayment:
    """Releasing withdraws the checkout first, so a payment can no longer arrive for a released hold."""

    def test_unpaid_checkout_is_withdrawn_and_the_hold_released(
        self, client: Client, hold: Hold, provider: ScriptedCheckouts, inventory: dict[str, Any],
        other_guardian: User, other_pupil: Pupil,
    ) -> None:
        attempt = open_attempt(provider, hold)

        response = release(client, hold)

        assert response.status_code == 200
        assert response.json()["status"] == "released"
        attempt.refresh_from_db()
        assert attempt.status == "failed"
        assert provider.calls[0] == f"deactivate {attempt.provider_reference}"
        taken = post(guardian_client(other_guardian), "/api/v1/holds", {
            "pupil_id": str(other_pupil.pk), "locker_id": str(inventory["locker"].pk),
        })
        assert taken.status_code == 200

    def test_failed_checkout_is_withdrawn_too(self, client: Client, hold: Hold, provider: ScriptedCheckouts) -> None:
        open_attempt(provider, hold, CheckoutStatus.FAILED)

        assert release(client, hold).json()["status"] == "released"

    def test_hold_past_its_deadline_is_reported_as_expired(self, client: Client, hold: Hold, provider: ScriptedCheckouts) -> None:
        open_attempt(provider, hold)
        past_deadline(hold)

        assert release(client, hold).json()["status"] == "expired"

    def test_paid_checkout_books_the_locker_instead(self, client: Client, hold: Hold, provider: ScriptedCheckouts) -> None:
        attempt = open_attempt(provider, hold, CheckoutStatus.PAID)

        response = release(client, hold)

        assert response.status_code == 409
        assert response.json()["detail"].startswith("Already paid")
        assert Booking.objects.get(hold=hold).status == "confirmed"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("succeeded", "consumed")

    def test_checkout_that_stays_payable_keeps_the_hold(self, client: Client, hold: Hold, provider: ScriptedCheckouts) -> None:
        provider.ignores_deactivation = True
        attempt = open_attempt(provider, hold)

        response = release(client, hold)

        assert response.status_code == 409
        assert response.json()["detail"].startswith("Payment in progress")
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    def test_provider_without_answer_changes_nothing(self, client: Client, hold: Hold, provider: ScriptedCheckouts) -> None:
        provider.unavailable = True
        attempt = open_attempt(provider, hold)

        response = release(client, hold)

        assert response.status_code == 503
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    @pytest.mark.parametrize("status", ["created", "unknown"])
    def test_attempt_without_a_checkout_at_the_provider_is_closed(
        self, client: Client, hold: Hold, provider: ScriptedCheckouts, status: str,
    ) -> None:
        attempt = PaymentAttempt.objects.create(hold=hold, provider=provider.name, amount_cents=2000, currency="EUR", status=status)

        response = release(client, hold)

        assert response.json()["status"] == "released"
        attempt.refresh_from_db()
        assert attempt.status == "failed"
        assert provider.calls == [f"find {attempt.pk}"]

    def test_checkout_found_by_reference_is_recorded_and_withdrawn(
        self, client: Client, hold: Hold, provider: ScriptedCheckouts,
    ) -> None:
        attempt = PaymentAttempt.objects.create(hold=hold, provider=provider.name, amount_cents=2000, currency="EUR", status="unknown")
        provider.by_reference[str(attempt.pk)] = ProviderCheckout(checkout_id="found-1", checkout_url="https://pay.example.invalid/found")
        provider.states["found-1"] = CheckoutState(
            checkout_id="found-1", reference=str(attempt.pk), status=CheckoutStatus.PENDING, amount_cents=2000, currency="EUR",
        )

        response = release(client, hold)

        assert response.json()["status"] == "released"
        attempt.refresh_from_db()
        assert (attempt.status, attempt.provider_reference) == ("failed", "found-1")
        assert "deactivate found-1" in provider.calls

    def test_hold_without_payment_is_released_without_asking_the_provider(
        self, client: Client, hold: Hold, provider: ScriptedCheckouts,
    ) -> None:
        assert release(client, hold).json()["status"] == "released"
        assert provider.calls == []

    def test_another_guardians_hold_is_not_found(
        self, hold: Hold, provider: ScriptedCheckouts, other_guardian: User,
    ) -> None:
        open_attempt(provider, hold)

        assert release(guardian_client(other_guardian), hold).status_code == 404
        assert provider.calls == []


class TestReconcilePayments:
    """Settles open attempts nobody checked once their hold's deadline has passed."""

    @staticmethod
    def reconcile() -> str:
        out = StringIO()
        call_command("reconcile_payments", stdout=out)
        return out.getvalue()

    def test_unpaid_attempt_past_the_deadline_is_closed(self, hold: Hold, provider: ScriptedCheckouts) -> None:
        attempt = open_attempt(provider, hold)
        past_deadline(hold)

        output = self.reconcile()

        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("failed", "expired")
        assert "1 closed" in output

    def test_paid_attempt_past_the_deadline_is_booked(self, hold: Hold, provider: ScriptedCheckouts) -> None:
        open_attempt(provider, hold, CheckoutStatus.PAID)
        past_deadline(hold)

        output = self.reconcile()

        assert Booking.objects.get(hold=hold).status == "confirmed"
        assert "1 booked" in output

    def test_attempt_before_the_deadline_is_left_to_the_guardian(self, hold: Hold, provider: ScriptedCheckouts) -> None:
        attempt = open_attempt(provider, hold)

        self.reconcile()

        attempt.refresh_from_db()
        assert attempt.status == "pending"
        assert provider.calls == []

    def test_provider_without_answer_leaves_the_attempt_for_the_next_run(
        self, hold: Hold, provider: ScriptedCheckouts,
    ) -> None:
        provider.unavailable = True
        attempt = open_attempt(provider, hold)
        past_deadline(hold)

        output = self.reconcile()

        attempt.refresh_from_db()
        assert attempt.status == "pending"
        assert "1 unanswered" in output


class TestLockerMapPaymentPending:
    def test_hold_with_an_open_payment_is_marked(
        self, client: Client, hold: Hold, provider: ScriptedCheckouts, inventory: dict[str, Any],
    ) -> None:
        open_attempt(provider, hold)

        own = client.get(f"/api/v1/pupils/{inventory['pupil'].pk}/locker-map").json()

        assert own["hold"]["payment_pending"] is True

    def test_hold_without_payment_is_not_marked(self, client: Client, hold: Hold, inventory: dict[str, Any]) -> None:
        own = client.get(f"/api/v1/pupils/{inventory['pupil'].pk}/locker-map").json()

        assert own["hold"]["payment_pending"] is False
