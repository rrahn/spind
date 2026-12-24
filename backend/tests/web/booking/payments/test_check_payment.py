import json
import logging
import traceback
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from allauth.account.models import EmailAddress
from django.db import OperationalError
from django.db.models import QuerySet
from django.test import Client
from django.utils import timezone

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.code_provisioning import provision_code
from locker_tools.web.booking.code_system import AccessCode, CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from locker_tools.web.booking.models import (
    Booking,
    Hold,
    Locker,
    LockerCodeChangeStatus,
    LockerSlot,
    PaymentAttempt,
    Pupil,
    User,
)
from locker_tools.web.booking.payments import (
    PaymentOutcome,
    PaymentResult,
    PaymentStatus,
    ProviderPayment,
    ProviderUnavailable,
    check_attempt,
)
from locker_tools.web.code_simulator.models import SimulatedLock
from locker_tools.web.code_system_registry import CodeSystemRegistry

pytestmark = pytest.mark.django_db


class PaymentReader:
    """Answers payment reads with a scripted result and records which payments were read."""

    name = "reader"

    def __init__(self) -> None:
        self.state: PaymentResult | ProviderUnavailable | None = None
        self.reads: list[str] = []
        self.while_asked: Callable[[], object] = lambda: None

    def payment_result(self, payment_id: str) -> PaymentResult:
        self.reads.append(payment_id)
        self.while_asked()
        if isinstance(self.state, ProviderUnavailable):
            raise self.state
        assert self.state is not None, "The test did not script a payment result."
        return self.state

    def find_payment(self, reference: str) -> ProviderPayment | None:
        raise AssertionError("Checking a payment must not look payments up by reference.")

    def start_payment(self, *args: Any, **kwargs: Any) -> ProviderPayment:
        raise AssertionError("Checking a payment must not start one.")


@pytest.fixture
def reader(monkeypatch: pytest.MonkeyPatch) -> PaymentReader:
    scripted = PaymentReader()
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


def state(attempt: PaymentAttempt, status: PaymentStatus, **changes: Any) -> PaymentResult:
    values: dict[str, Any] = {
        "id": attempt.provider_reference, "reference": str(attempt.pk), "status": status,
        "amount_cents": attempt.amount_cents, "currency": attempt.currency,
    }
    return PaymentResult(**(values | changes))


class TestPaidCheckout:
    def test_paid_checkout_consumes_the_hold_and_confirms_the_booking(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)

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
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(minutes=5))
        reader.state = state(attempt, PaymentStatus.PAID)

        assert check(client, attempt).json()["status"] == "booked"
        assert Booking.objects.filter(hold=hold, status="confirmed").exists()

    def test_checking_a_booked_attempt_again_returns_the_booking_without_asking_the_provider(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)
        first = check(client, attempt).json()
        reader.reads.clear()

        assert check(client, attempt).json() == first
        assert reader.reads == []
        assert Booking.objects.filter(hold=hold).count() == 1


    @pytest.mark.parametrize("status", [PaymentStatus.OPEN, PaymentStatus.DECLINED])
    def test_unpaid_answer_after_another_check_booked_returns_the_booking(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader, status: PaymentStatus,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)
        booked = check(client, attempt).json()
        PaymentAttempt.objects.filter(pk=attempt.pk).update(status="pending")
        reader.state = state(attempt, status)
        reader.while_asked = lambda: PaymentAttempt.objects.filter(pk=attempt.pk).update(status="succeeded")

        assert check(client, attempt).json() == booked


class FailingCodeSystem:
    """Fails every code change with the scripted error."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def current_code(self, lock_ref: str) -> AccessCode:
        raise AssertionError("Issuing a code must not read the current one.")

    def new_code(self, lock_ref: str) -> AccessCode:
        raise self.error


class TestCodeAfterPayment:
    """The booking that a paid check creates gets exactly one fresh code; any failure is left to staff."""

    @pytest.fixture
    def simulated_lock(self, inventory: dict[str, Any]) -> str:
        Locker.objects.filter(pk=inventory["locker"].pk).update(code_system="SimulatorCodeSystem", lock_ref="sim-1")
        code_systems().get("SimulatorCodeSystem").provision_lock("sim-1")  # type: ignore[attr-defined]
        return "sim-1"

    @staticmethod
    def failing(monkeypatch: pytest.MonkeyPatch, inventory: dict[str, Any], error: Exception) -> None:
        registry = CodeSystemRegistry()
        registry.register(FailingCodeSystem(error))
        monkeypatch.setattr("locker_tools.web.booking.code_provisioning.code_systems", lambda: registry)
        Locker.objects.filter(pk=inventory["locker"].pk).update(code_system="FailingCodeSystem", lock_ref="9876")

    def test_paid_check_issues_one_fresh_code(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader, simulated_lock: str,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)

        with django_capture_on_commit_callbacks(execute=True):
            assert check(client, attempt).json()["status"] == "booked"
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            assert check(client, attempt).json()["status"] == "booked"

        assert callbacks == []
        change = LockerCodeChangeStatus.objects.get(locker_id=hold.slot.locker_id)
        assert (change.status, change.error_message) == ("ready", "")
        assert change.started_at is not None
        assert SimulatedLock.objects.get(lock_ref=simulated_lock).generation == 1

    @pytest.mark.parametrize("error", [
        LockUnknown("lock 9876 code 1234"),
        CodeSystemUnavailable("lock 9876 code 1234"),
        OutcomeUnknown("lock 9876 code 1234"),
        RuntimeError("lock 9876 code 1234"),
    ])
    def test_failed_code_change_keeps_the_booking_and_records_an_error(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader, inventory: dict[str, Any],
        monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any, error: Exception,
    ) -> None:
        self.failing(monkeypatch, inventory, error)
        reader.state = state(attempt, PaymentStatus.PAID)

        with django_capture_on_commit_callbacks(execute=True):
            assert check(client, attempt).json()["status"] == "booked"

        assert Booking.objects.filter(hold=hold, status="confirmed").exists()
        change = LockerCodeChangeStatus.objects.get(locker_id=hold.slot.locker_id)
        assert change.status == "error"
        assert change.error_message
        assert "1234" not in change.error_message

    @pytest.mark.parametrize("error", [OutcomeUnknown("lock 9876 code 1234"), RuntimeError("lock 9876 code 1234")])
    def test_failed_error_record_never_carries_the_code_system_error(
        self, hold: Hold, inventory: dict[str, Any], monkeypatch: pytest.MonkeyPatch, error: Exception,
    ) -> None:
        self.failing(monkeypatch, inventory, error)
        LockerCodeChangeStatus.objects.create(locker=inventory["locker"], status="pending", started_at=timezone.now())

        def lost_connection(*args: Any, **kwargs: Any) -> int:
            raise OperationalError("connection lost")
        monkeypatch.setattr(QuerySet, "update", lost_connection)

        with pytest.raises(OperationalError) as failure:
            provision_code(inventory["locker"].pk)

        assert "1234" not in "".join(traceback.format_exception(failure.value))

    def test_locker_without_a_code_system_records_an_error(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)

        with django_capture_on_commit_callbacks(execute=True):
            assert check(client, attempt).json()["status"] == "booked"

        change = LockerCodeChangeStatus.objects.get(locker_id=hold.slot.locker_id)
        assert (change.status, bool(change.error_message)) == ("error", True)

    def test_paid_check_that_books_nothing_changes_no_code(
        self, client: Client, attempt: PaymentAttempt, reader: PaymentReader, simulated_lock: str,
        django_capture_on_commit_callbacks: Any,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID, amount_cents=1999)

        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            assert check(client, attempt).json()["status"] == "pending"

        assert callbacks == []
        assert not LockerCodeChangeStatus.objects.exists()
        assert SimulatedLock.objects.get(lock_ref=simulated_lock).generation == 0


class TestCheckWithoutPaymentAccount:
    """Answers from the database need no payment account; only asking the provider does."""

    def test_booked_attempt_answers_without_a_payment_account(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID)
        booked = check(client, attempt).json()
        monkeypatch.undo()

        assert check(client, attempt).json() == booked

    def test_attempt_of_another_guardian_is_not_found_without_a_payment_account(
        self, attempt: PaymentAttempt, other_guardian: User,
    ) -> None:
        assert check(guardian_client(other_guardian), attempt).status_code == 404

    def test_open_attempt_is_unavailable_without_a_payment_account(self, client: Client, attempt: PaymentAttempt) -> None:
        assert check(client, attempt).status_code == 503


class TestUnconfirmablePayment:
    """A paid checkout that does not match its attempt is a defect: no booking, the attempt stays open, an error is logged."""

    @pytest.mark.parametrize("changes", [
        {"amount_cents": 1999},
        {"currency": "USD"},
        {"reference": "another-attempt"},
        {"id": "another-checkout"},
    ])
    def test_mismatching_paid_checkout_books_nothing_and_stays_open(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
        caplog: pytest.LogCaptureFixture, changes: dict[str, Any],
    ) -> None:
        reader.state = state(attempt, PaymentStatus.PAID, **changes)

        with caplog.at_level(logging.ERROR):
            response = check(client, attempt)

        assert response.json()["status"] == "pending"
        assert not Booking.objects.exists()
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")
        assert str(attempt.pk) in caplog.text

    @pytest.mark.parametrize("changes", [{"reference": "another-attempt"}, {"id": "another-checkout"}])
    def test_closed_answer_for_another_checkout_closes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
        caplog: pytest.LogCaptureFixture, changes: dict[str, Any],
    ) -> None:
        reader.state = state(attempt, PaymentStatus.CLOSED, **changes)

        with caplog.at_level(logging.ERROR):
            response = check(client, attempt)

        assert response.json()["status"] == "pending"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")
        assert str(attempt.pk) in caplog.text

    def test_paid_checkout_that_would_double_book_the_pupil_books_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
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
        reader.state = state(attempt, PaymentStatus.PAID)

        with caplog.at_level(logging.ERROR):
            assert check(client, attempt).json()["status"] == "pending"

        assert not Booking.objects.filter(hold=hold).exists()
        attempt.refresh_from_db()
        assert attempt.status == "pending"
        assert str(attempt.pk) in caplog.text


class TestUnpaidCheckout:
    def test_open_checkout_changes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.OPEN)

        assert check(client, attempt).json()["status"] == "pending"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    def test_declined_checkout_keeps_the_hold_so_the_guardian_can_retry_on_the_same_checkout(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.DECLINED)

        data = check(client, attempt).json()

        assert (data["status"], data["checkout_url"]) == ("failed", attempt.checkout_url)
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    @pytest.mark.parametrize(("deadline", "hold_status"), [
        (timedelta(minutes=10), "released"),
        (timedelta(minutes=-1), "expired"),
    ])
    def test_closed_checkout_closes_the_attempt_and_frees_the_locker(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
        deadline: timedelta, hold_status: str,
    ) -> None:
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() + deadline)
        reader.state = state(attempt, PaymentStatus.CLOSED)

        assert check(client, attempt).json() == {
            "id": str(attempt.pk), "status": "closed", "checkout_url": attempt.checkout_url, "booking_id": None,
        }
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("failed", hold_status)

    def test_checking_a_closed_attempt_again_does_not_ask_the_provider(
        self, client: Client, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.CLOSED)
        check(client, attempt)
        reader.reads.clear()

        assert check(client, attempt).json()["status"] == "closed"
        assert reader.reads == []


class TestCheckWithoutAnswer:
    def test_unavailable_provider_returns_503_and_changes_nothing(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        reader.state = ProviderUnavailable("timeout")

        response = check(client, attempt)

        assert response.status_code == 503
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("pending", "active")

    @pytest.mark.parametrize("status", ["created", "unknown"])
    def test_attempt_without_a_checkout_yet_is_pending_without_asking_the_provider(
        self, client: Client, attempt: PaymentAttempt, reader: PaymentReader, status: str,
    ) -> None:
        PaymentAttempt.objects.filter(pk=attempt.pk).update(status=status, provider_reference=None)

        assert check(client, attempt).json()["status"] == "pending"
        assert reader.reads == []

    @pytest.mark.parametrize("status", ["created", "unknown"])
    def test_attempt_without_a_checkout_past_its_deadline_closes_without_asking_the_provider(
        self, client: Client, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader, status: str,
    ) -> None:
        # Nobody got its payment link, so nobody can pay it.
        PaymentAttempt.objects.filter(pk=attempt.pk).update(status=status, provider_reference=None, checkout_url="")
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))

        assert check(client, attempt).json()["status"] == "closed"
        attempt.refresh_from_db()
        hold.refresh_from_db()
        assert (attempt.status, hold.status) == ("failed", "expired")
        assert reader.reads == []

    def test_attempt_that_got_its_checkout_meanwhile_is_not_closed(
        self, hold: Hold, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        stale = PaymentAttempt.objects.get(pk=attempt.pk)
        stale.provider_reference = None
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        reader.state = state(attempt, PaymentStatus.OPEN)

        assert check_attempt(stale, lambda: reader).outcome == PaymentOutcome.PENDING
        attempt.refresh_from_db()
        assert attempt.status == "pending"


class TestCheckAccess:
    def test_attempt_of_another_guardian_is_not_found(
        self, attempt: PaymentAttempt, other_guardian: User, reader: PaymentReader,
    ) -> None:
        assert check(guardian_client(other_guardian), attempt).status_code == 404
        assert reader.reads == []

    def test_unverified_guardian_cannot_check(
        self, client: Client, guardian: User, attempt: PaymentAttempt, reader: PaymentReader,
    ) -> None:
        EmailAddress.objects.filter(user=guardian).update(verified=False)

        assert check(client, attempt).status_code == 403
        assert reader.reads == []


@pytest.fixture
def other_pupil(inventory: dict[str, Any], other_guardian: User) -> Pupil:
    return Pupil.objects.create(
        guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
        current_class=inventory["group"],
    )


class TestLockerAfterCheck:
    def test_locker_of_a_closed_attempt_can_be_held_by_another_pupil(
        self, client: Client, attempt: PaymentAttempt, reader: PaymentReader,
        inventory: dict[str, Any], other_guardian: User, other_pupil: Pupil,
    ) -> None:
        reader.state = state(attempt, PaymentStatus.CLOSED)
        check(client, attempt)

        response = post(guardian_client(other_guardian), "/api/v1/holds", {
            "pupil_id": str(other_pupil.pk), "locker_id": str(inventory["locker"].pk),
        })

        assert response.status_code == 200
