import json
import logging
from datetime import timedelta
from typing import Any

import pytest
from allauth.account.models import EmailAddress
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import Booking, Hold, Locker, LockerSlot, PaymentAttempt, Pupil, User
from locker_tools.web.booking.payments import CheckoutState, CheckoutStatus, ProviderCheckout, ProviderUnavailable

pytestmark = pytest.mark.django_db


class CheckoutReader:
    """Answers checkout reads with a scripted state and records which checkouts were read."""

    name = "reader"

    def __init__(self) -> None:
        self.state: CheckoutState | ProviderUnavailable | None = None
        self.reads: list[str] = []

    def get_checkout(self, checkout_id: str) -> CheckoutState:
        self.reads.append(checkout_id)
        if isinstance(self.state, ProviderUnavailable):
            raise self.state
        assert self.state is not None, "The test did not script a checkout state."
        return self.state

    def find_checkout_by_reference(self, reference: str) -> ProviderCheckout | None:
        raise AssertionError("Checking a payment must not look checkouts up by reference.")

    def create_checkout(self, *args: Any, **kwargs: Any) -> ProviderCheckout:
        raise AssertionError("Checking a payment must not create a checkout.")


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> CheckoutReader:
    scripted = CheckoutReader()
    monkeypatch.setattr("locker_tools.web.api.payment_provider", lambda: scripted)
    return scripted


def post(client: Client, path: str, data: dict[str, Any] | None = None) -> Any:
    return client.post(path, data=json.dumps(data or {}), content_type="application/json")


def check(client: Client, attempt: PaymentAttempt) -> Any:
    return post(client, f"/api/v1/payment-attempts/{attempt.pk}/check")


def guardian_client(user: User) -> Client:
    result = Client()
    result.force_login(user)
    return result


@pytest.fixture
def hold(client: Client, inventory: dict[str, Any]) -> Hold:
    response = post(client, "/api/v1/holds", {"pupil_id": str(inventory["pupil"].pk), "locker_id": str(inventory["locker"].pk)})
    assert response.status_code == 200
    return Hold.objects.get(pk=response.json()["id"])


@pytest.fixture
def attempt(hold: Hold) -> PaymentAttempt:
    created = PaymentAttempt.objects.create(
        hold=hold, provider="reader", amount_cents=2000, currency="EUR", status="pending",
        checkout_url="https://pay.example.invalid/1",
    )
    created.provider_reference = f"checkout-{created.pk}"
    created.save(update_fields=["provider_reference"])
    return created


def state(attempt: PaymentAttempt, status: CheckoutStatus, **changes: Any) -> CheckoutState:
    values: dict[str, Any] = {
        "checkout_id": attempt.provider_reference, "reference": str(attempt.pk), "status": status,
        "amount_cents": attempt.amount_cents, "currency": attempt.currency,
    }
    return CheckoutState(**(values | changes))


class TestPaidCheckout:
    def test_paid_checkout_consumes_the_hold_and_confirms_the_booking(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.PAID)

        response = check(client, attempt)

        assert response.status_code == 200
        booking = Booking.objects.get(hold=hold)
        assert response.json() == {
            "id": str(attempt.pk), "status": "booked", "checkout_url": attempt.checkout_url, "booking_id": str(booking.pk),
        }
        assert (booking.status, booking.slot_id, booking.pupil_id, booking.school_year_id, booking.class_label) == (
            "confirmed", hold.slot_id, hold.pupil_id, hold.school_year_id, hold.class_label,
        )
        assert (booking.amount_cents, booking.currency) == (2000, "EUR")
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("succeeded", "consumed")
        assert reader.reads == [attempt.provider_reference]

    def test_payment_verified_after_the_deadline_still_books(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(minutes=5))
        reader.state = state(attempt, CheckoutStatus.PAID)

        assert check(client, attempt).json()["status"] == "booked"
        assert Booking.objects.filter(hold=hold, status="confirmed").exists()

    def test_checking_a_booked_attempt_again_returns_the_booking_without_asking_the_provider(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.PAID)
        first = check(client, attempt).json()
        reader.reads.clear()

        assert check(client, attempt).json() == first
        assert reader.reads == []
        assert Booking.objects.filter(hold=hold).count() == 1


class TestUnconfirmablePayment:
    """A paid checkout that does not match its attempt is a defect: no booking, the attempt stays open, an error is logged."""

    @pytest.mark.parametrize("changes", [
        {"amount_cents": 1999},
        {"currency": "USD"},
        {"reference": "another-attempt"},
        {"checkout_id": "another-checkout"},
    ])
    def test_mismatching_paid_checkout_books_nothing_and_stays_open(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
        caplog: pytest.LogCaptureFixture, changes: dict[str, Any],
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.PAID, **changes)

        with caplog.at_level(logging.ERROR):
            response = check(client, attempt)

        assert response.json()["status"] == "pending"
        assert not Booking.objects.exists()
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")
        assert str(attempt.pk) in caplog.text

    @pytest.mark.parametrize("changes", [{"reference": "another-attempt"}, {"checkout_id": "another-checkout"}])
    def test_expired_answer_for_another_checkout_closes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
        caplog: pytest.LogCaptureFixture, changes: dict[str, Any],
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.EXPIRED, **changes)

        with caplog.at_level(logging.ERROR):
            response = check(client, attempt)

        assert response.json()["status"] == "pending"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")
        assert str(attempt.pk) in caplog.text

    def test_paid_checkout_that_would_double_book_the_pupil_books_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
        inventory: dict[str, Any], caplog: pytest.LogCaptureFixture,
    ) -> None:
        other_locker = Locker.objects.create(unit=inventory["unit"], compartment=2)
        other_hold = Hold.objects.create(
            slot=LockerSlot.objects.create(locker=other_locker, school_year=inventory["year"]), pupil=inventory["pupil"],
            school_year=inventory["year"], class_label="7A", expires_at=timezone.now(), status="consumed",
        )
        Booking.objects.create(
            slot=other_hold.slot, pupil=inventory["pupil"], school_year=inventory["year"], class_label="7A",
            hold=other_hold, status="confirmed", amount_cents=2000, currency="EUR",
        )
        reader.state = state(attempt, CheckoutStatus.PAID)

        with caplog.at_level(logging.ERROR):
            assert check(client, attempt).json()["status"] == "pending"

        assert not Booking.objects.filter(hold=hold).exists()
        attempt.refresh_from_db()
        assert attempt.status == "pending"
        assert str(attempt.pk) in caplog.text


class TestUnpaidCheckout:
    def test_pending_checkout_changes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.PENDING)

        assert check(client, attempt).json()["status"] == "pending"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    def test_failed_checkout_keeps_the_hold_so_the_guardian_can_retry_on_the_same_checkout(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.FAILED)

        data = check(client, attempt).json()

        assert (data["status"], data["checkout_url"]) == ("failed", attempt.checkout_url)
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    @pytest.mark.parametrize(("deadline", "hold_status"), [
        (timedelta(minutes=10), "released"),
        (timedelta(minutes=-1), "expired"),
    ])
    def test_expired_checkout_closes_the_attempt_and_frees_the_locker(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
        deadline: timedelta, hold_status: str,
    ) -> None:
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() + deadline)
        reader.state = state(attempt, CheckoutStatus.EXPIRED)

        assert check(client, attempt).json() == {
            "id": str(attempt.pk), "status": "closed", "checkout_url": attempt.checkout_url, "booking_id": None,
        }
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("failed", hold_status)

    def test_checking_a_closed_attempt_again_does_not_ask_the_provider(
        self, client: Client, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.EXPIRED)
        check(client, attempt)
        reader.reads.clear()

        assert check(client, attempt).json()["status"] == "closed"
        assert reader.reads == []


class TestCheckWithoutAnswer:
    def test_unavailable_provider_returns_503_and_changes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        reader.state = ProviderUnavailable("timeout")

        response = check(client, attempt)

        assert response.status_code == 503
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    @pytest.mark.parametrize("status", ["created", "unknown"])
    def test_attempt_without_a_checkout_yet_is_pending_without_asking_the_provider(
        self, client: Client, attempt: PaymentAttempt, reader: CheckoutReader, status: str,
    ) -> None:
        PaymentAttempt.objects.filter(pk=attempt.pk).update(status=status, provider_reference=None)

        assert check(client, attempt).json()["status"] == "pending"
        assert reader.reads == []


class TestCheckAccess:
    def test_attempt_of_another_guardian_is_not_found(
        self, attempt: PaymentAttempt, other_guardian: User, reader: CheckoutReader,
    ) -> None:
        assert check(guardian_client(other_guardian), attempt).status_code == 404
        assert reader.reads == []

    def test_unverified_guardian_cannot_check(
        self, client: Client, guardian: User, attempt: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        EmailAddress.objects.filter(user=guardian).update(verified=False)

        assert check(client, attempt).status_code == 403
        assert reader.reads == []


class TestFakePaymentOutcome:
    """The test payment page settles a fake checkout; the check then reads it like a real provider's."""

    @pytest.fixture
    def started(self, client: Client, hold: Hold) -> PaymentAttempt:
        response = post(client, f"/api/v1/holds/{hold.pk}/checkout")
        assert response.status_code == 200
        return PaymentAttempt.objects.get(pk=response.json()["id"])

    def outcome(self, client: Client, attempt: PaymentAttempt, outcome: str) -> Any:
        return post(client, f"/api/v1/test-payments/{attempt.pk}/outcome", {"outcome": outcome})

    @pytest.mark.parametrize(("outcome", "status"), [("paid", "booked"), ("failed", "failed"), ("expired", "closed")])
    def test_settled_fake_checkout_is_checked_like_a_provider_checkout(
        self, client: Client, started: PaymentAttempt, outcome: str, status: str,
    ) -> None:
        assert self.outcome(client, started, outcome).status_code == 204

        assert check(client, started).json()["status"] == status

    def test_fake_checkout_stays_pending_until_settled(self, client: Client, started: PaymentAttempt) -> None:
        assert check(client, started).json()["status"] == "pending"

    def test_fake_checkout_the_backend_forgot_cannot_be_paid_any_more(
        self, client: Client, attempt: PaymentAttempt,
    ) -> None:
        PaymentAttempt.objects.filter(pk=attempt.pk).update(provider="fake", provider_reference=f"fake-{attempt.pk}")

        assert self.outcome(client, attempt, "paid").status_code == 409
        assert check(client, attempt).json()["status"] == "closed"

    def test_outcome_is_not_available_with_a_real_provider(
        self, client: Client, started: PaymentAttempt, reader: CheckoutReader,
    ) -> None:
        assert self.outcome(client, started, "paid").status_code == 404

    def test_outcome_of_another_guardians_attempt_is_not_found(
        self, started: PaymentAttempt, other_guardian: User,
    ) -> None:
        assert self.outcome(guardian_client(other_guardian), started, "paid").status_code == 404

    def test_unknown_outcome_is_rejected(self, client: Client, started: PaymentAttempt) -> None:
        assert self.outcome(client, started, "refunded").status_code == 422


@pytest.fixture
def other_pupil(inventory: dict[str, Any], other_guardian: User) -> Pupil:
    return Pupil.objects.create(
        guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
        current_class=inventory["group"],
    )


class TestLockerAfterCheck:
    def test_locker_of_a_closed_attempt_can_be_held_by_another_pupil(
        self, client: Client, attempt: PaymentAttempt, reader: CheckoutReader,
        inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        reader.state = state(attempt, CheckoutStatus.EXPIRED)
        check(client, attempt)

        response = post(guardian_client(other_guardian), "/api/v1/holds", {
            "pupil_id": str(other_pupil.pk), "locker_id": str(inventory["locker"].pk),
        })

        assert response.status_code == 200
