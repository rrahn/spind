import json
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from allauth.account.models import EmailAddress
from django.db import IntegrityError, transaction
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import Hold, Locker, PaymentAttempt, Pupil, User
from locker_tools.web.booking.payments import ProviderPayment, ProviderUnavailable

pytestmark = pytest.mark.django_db


class ScriptedProvider:
    """Records calls; each start raises the next scripted exception, or succeeds once the script is used up."""

    name = "scripted"

    def __init__(self) -> None:
        self.failures: list[Exception] = []
        self.created: list[dict[str, Any]] = []
        self.while_starting: Callable[[], object] = lambda: None

    def start_payment(
        self, reference: str, amount_cents: int, currency: str, *, valid_until: datetime, description: str,
        redirect_url: str,
    ) -> ProviderPayment:
        self.created.append({
            "reference": reference, "amount_cents": amount_cents, "currency": currency, "valid_until": valid_until,
            "redirect_url": redirect_url,
        })
        self.while_starting()
        if self.failures:
            raise self.failures.pop(0)
        return self.payment(reference)

    def find_payment(self, reference: str) -> ProviderPayment | None:
        return self.payment(reference)

    @staticmethod
    def payment(reference: str) -> ProviderPayment:
        return ProviderPayment(id=f"scripted-{reference}", pay_url=f"https://pay.example.invalid/{reference}")


@pytest.fixture
def provider(monkeypatch: pytest.MonkeyPatch) -> ScriptedProvider:
    scripted = ScriptedProvider()
    monkeypatch.setattr("locker_tools.web.api.payment_provider", lambda: scripted)
    return scripted


def post(client: Client, path: str, data: dict[str, Any] | None = None) -> Any:
    return client.post(path, data=json.dumps(data or {}), content_type="application/json")


def hold_locker(client: Client, pupil: Pupil, locker: Locker) -> Hold:
    response = post(client, "/api/v1/holds", {"pupil_id": str(pupil.pk), "locker_id": str(locker.pk)})
    assert response.status_code == 200
    return Hold.objects.get(pk=response.json()["id"])


def checkout(client: Client, hold: Hold, data: dict[str, Any] | None = None) -> Any:
    return post(client, f"/api/v1/holds/{hold.pk}/checkout", data)


def guardian_client(user: User) -> Client:
    result = Client()
    result.force_login(user)
    return result


class TestStartCheckout:
    def test_attempt_takes_price_from_the_school_year_and_checkout_lasts_as_long_as_the_hold(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider, settings: Any,
    ) -> None:
        settings.FRONTEND_URL = "https://spind.example.invalid"
        inventory["year"].price_cents = 2350
        inventory["year"].save(update_fields=["price_cents"])
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])

        response = checkout(client, hold, {"amount_cents": 1, "currency": "USD"})

        assert response.status_code == 200
        data = response.json()
        attempt = PaymentAttempt.objects.get(hold=hold)
        assert data == {
            "id": str(attempt.pk), "status": "pending", "checkout_url": f"https://pay.example.invalid/{attempt.pk}",
            "expires_at": data["expires_at"],
        }
        assert abs(datetime.fromisoformat(data["expires_at"]) - hold.expires_at) < timedelta(milliseconds=1)
        assert (attempt.amount_cents, attempt.currency, attempt.provider) == (2350, "EUR", "scripted")
        assert attempt.provider_reference == f"scripted-{attempt.pk}"
        assert provider.created == [
            {
                "reference": str(attempt.pk), "amount_cents": 2350, "currency": "EUR", "valid_until": hold.expires_at,
                "redirect_url": f"https://spind.example.invalid/konto/zahlung/{attempt.pk}",
            },
        ]

    def test_repeated_call_returns_the_same_checkout_without_asking_the_provider_again(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider,
    ) -> None:
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        first = checkout(client, hold).json()

        assert checkout(client, hold).json() == first
        assert len(provider.created) == 1
        assert PaymentAttempt.objects.filter(hold=hold).count() == 1

    def test_without_a_sumup_account_payment_is_unavailable_and_nothing_is_started(
        self, client: Client, inventory: dict[str, Any], settings: Any,
    ) -> None:
        settings.SUMUP_API_KEY = ""
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])

        response = checkout(client, hold)

        assert response.status_code == 503
        assert "try again" in response.json()["detail"]
        assert not PaymentAttempt.objects.exists()


class TestCheckoutRecovery:
    def test_unavailable_provider_leaves_the_attempt_unknown(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider,
    ) -> None:
        provider.failures = [ProviderUnavailable("timeout")]
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])

        response = checkout(client, hold)

        assert response.status_code == 503
        assert "try again" in response.json()["detail"]
        attempt = PaymentAttempt.objects.get(hold=hold)
        assert (attempt.status, attempt.provider_reference, attempt.checkout_url) == ("unknown", None, "")

    def test_retry_after_the_timeout_starts_the_payment_again_with_the_same_reference(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider,
    ) -> None:
        provider.failures = [ProviderUnavailable("timeout")]
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        checkout(client, hold)

        response = checkout(client, hold)

        assert response.status_code == 200
        attempt = PaymentAttempt.objects.get(hold=hold)
        assert response.json()["id"] == str(attempt.pk)
        assert (attempt.status, attempt.provider_reference) == ("pending", f"scripted-{attempt.pk}")
        assert [call["reference"] for call in provider.created] == [str(attempt.pk)] * 2


    def test_checkout_answered_after_its_attempt_was_closed_hands_out_no_payment_link(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider,
    ) -> None:
        # SumUp answers slowly while the deadline passes and reconciling closes the attempt that has no link yet.
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        provider.while_starting = lambda: PaymentAttempt.objects.filter(hold=hold).update(status="failed")

        response = checkout(client, hold)

        assert response.status_code == 409
        assert "checkout_url" not in response.json()
        assert PaymentAttempt.objects.get(hold=hold).checkout_url == ""


class TestCheckoutRejections:
    @pytest.mark.parametrize("change", [
        {"expires_at": timezone.now() - timedelta(seconds=1)},
        {"status": Hold.Status.RELEASED},
        {"status": Hold.Status.EXPIRED},
        {"status": Hold.Status.CONSUMED},
    ])
    def test_hold_that_ended_cannot_be_paid(
        self, client: Client, inventory: dict[str, Any], provider: ScriptedProvider, change: dict[str, Any],
    ) -> None:
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        Hold.objects.filter(pk=hold.pk).update(**change)

        assert checkout(client, hold).status_code == 409
        assert not PaymentAttempt.objects.exists()
        assert provider.created == []

    def test_hold_of_another_guardian_is_not_found(
        self, client: Client, inventory: dict[str, Any], other_guardian: User, provider: ScriptedProvider,
    ) -> None:
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])

        assert checkout(guardian_client(other_guardian), hold).status_code == 404
        assert not PaymentAttempt.objects.exists()

    def test_unverified_guardian_cannot_start_a_checkout(
        self, client: Client, guardian: User, inventory: dict[str, Any], provider: ScriptedProvider,
    ) -> None:
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        EmailAddress.objects.filter(user=guardian).update(verified=False)

        assert checkout(client, hold).status_code == 403
        assert not PaymentAttempt.objects.exists()


class TestOneOpenAttemptPerHold:
    @pytest.fixture
    def hold(self, client: Client, inventory: dict[str, Any]) -> Hold:
        return hold_locker(client, inventory["pupil"], inventory["locker"])

    @pytest.mark.parametrize("status", ["created", "pending", "unknown"])
    def test_database_rejects_a_second_open_attempt(self, hold: Hold, status: str) -> None:
        PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending")

        with pytest.raises(IntegrityError) as duplicate, transaction.atomic():
            PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status=status)
        assert duplicate.value.__cause__.diag.constraint_name == "one_open_payment_attempt_per_hold"  # type: ignore[union-attr]

    def test_a_failed_attempt_allows_a_new_checkout(self, client: Client, hold: Hold, provider: ScriptedProvider) -> None:
        failed = PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="failed")

        data = checkout(client, hold).json()

        assert data["status"] == "pending"
        assert data["id"] != str(failed.pk)


class TestHoldWithOpenPaymentAttempt:
    """A hold whose payment is unresolved keeps its locker after the deadline."""

    @pytest.fixture
    def hold(self, client: Client, inventory: dict[str, Any]) -> Hold:
        hold = hold_locker(client, inventory["pupil"], inventory["locker"])
        PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending")
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        return hold

    @pytest.fixture
    def other_pupil(self, inventory: dict[str, Any], other_guardian: User) -> Pupil:
        return Pupil.objects.create(
            guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
            current_class=inventory["group"],
        )

    def test_hold_on_another_locker_does_not_expire_it(
        self, hold: Hold, inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        other_locker = Locker.objects.create(unit=inventory["unit"], compartment=2)

        hold_locker(guardian_client(other_guardian), other_pupil, other_locker)

        hold.refresh_from_db()
        assert hold.status == Hold.Status.ACTIVE

    def test_locker_cannot_be_held_by_another_pupil(
        self, hold: Hold, inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        response = post(guardian_client(other_guardian), "/api/v1/holds", {
            "pupil_id": str(other_pupil.pk), "locker_id": str(inventory["locker"].pk),
        })

        assert response.status_code == 409

    def test_locker_map_shows_the_locker_as_held(
        self, client: Client, hold: Hold, inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        own = client.get(f"/api/v1/pupils/{inventory['pupil'].pk}/locker-map").json()
        other = guardian_client(other_guardian).get(f"/api/v1/pupils/{other_pupil.pk}/locker-map").json()

        assert own["units"][0]["compartments"][0]["status"] == "held_by_pupil"
        assert own["hold"]["id"] == str(hold.pk)
        assert own["hold"]["payment_pending"] is True
        assert other["units"][0]["compartments"][0]["status"] == "taken"

    def test_hold_is_not_reported_as_expired(self, client: Client, hold: Hold) -> None:
        assert client.get("/api/v1/holds").json()["items"][0]["status"] == "active"

    def test_hold_cannot_be_released(self, client: Client, hold: Hold) -> None:
        response = post(client, f"/api/v1/holds/{hold.pk}/release")

        assert response.status_code == 409
        assert response.json()["detail"].startswith("Payment in progress")
        hold.refresh_from_db()
        assert hold.status == Hold.Status.ACTIVE

    def test_hold_whose_payment_failed_expires_at_the_deadline(
        self, client: Client, hold: Hold, inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        PaymentAttempt.objects.filter(hold=hold).update(status="failed")

        hold_locker(guardian_client(other_guardian), other_pupil, inventory["locker"])

        hold.refresh_from_db()
        assert hold.status == Hold.Status.EXPIRED
