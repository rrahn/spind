import io
from datetime import timedelta
from typing import Any

import pytest
from django.core.management import call_command
from django.utils import timezone

from locker_tools.web.booking.models import Booking, Hold, Locker, PaymentAttempt, Pupil, User
from locker_tools.web.booking.payments import (
    PaymentResult,
    PaymentStatus,
    ProviderPayment,
    ProviderUnavailable,
)
from locker_tools.web.booking.services import acquire_hold

pytestmark = pytest.mark.django_db


class SumUpAnswers:
    """Answers each payment read with the scripted status of that payment, or raises the scripted error."""

    name = "sumup"

    def __init__(self) -> None:
        self.answers: dict[str, PaymentStatus | ProviderUnavailable] = {}
        self.attempts: dict[str, PaymentAttempt] = {}
        self.reads: list[str] = []

    def payment_result(self, payment_id: str) -> PaymentResult:
        self.reads.append(payment_id)
        answer = self.answers[payment_id]
        if isinstance(answer, ProviderUnavailable):
            raise answer
        attempt = self.attempts[payment_id]
        return PaymentResult(
            id=payment_id, reference=str(attempt.pk), status=answer, amount_cents=attempt.amount_cents,
            currency=attempt.currency,
        )

    def find_payment(self, reference: str) -> ProviderPayment | None:
        raise AssertionError("Reconciling must not look payments up by reference.")

    def start_payment(self, *args: Any, **kwargs: Any) -> ProviderPayment:
        raise AssertionError("Reconciling must not start a payment.")


@pytest.fixture
def sumup(monkeypatch: pytest.MonkeyPatch) -> SumUpAnswers:
    answers = SumUpAnswers()
    monkeypatch.setattr("locker_tools.web.booking.management.commands.reconcile_payments.payment_provider", lambda: answers)
    return answers


@pytest.fixture
def hold(inventory: dict[str, Any], guardian: User) -> Hold:
    return acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)


@pytest.fixture
def other_hold(inventory: dict[str, Any], other_guardian: User) -> Hold:
    pupil = Pupil.objects.create(
        guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
        current_class=inventory["group"],
    )
    locker = Locker.objects.create(unit=inventory["locker"].unit, compartment=2)
    return acquire_hold(other_guardian, pupil.pk, locker.pk)


def paying(hold: Hold, sumup: SumUpAnswers, status: PaymentStatus | ProviderUnavailable) -> PaymentAttempt:
    """An attempt whose payment link was handed out and SumUp's current answer about it."""
    attempt = PaymentAttempt.objects.create(
        hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending",
        checkout_url="https://checkout.sumup.com/pay/1",
    )
    attempt.provider_reference = f"checkout-{attempt.pk}"
    attempt.save(update_fields=["provider_reference"])
    sumup.answers[attempt.provider_reference] = status
    sumup.attempts[attempt.provider_reference] = attempt
    return attempt


def past_deadline(hold: Hold) -> None:
    Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(minutes=1))


def reconcile() -> str:
    out = io.StringIO()
    call_command("reconcile_payments", stdout=out)
    return out.getvalue()


def statuses(attempt: PaymentAttempt, hold: Hold) -> tuple[str, str]:
    attempt.refresh_from_db()
    hold.refresh_from_db()
    return attempt.status, hold.status


class TestReconcilePayments:
    def test_paid_payment_is_booked_although_nobody_checked_it(self, hold: Hold, sumup: SumUpAnswers) -> None:
        attempt = paying(hold, sumup, PaymentStatus.PAID)

        output = reconcile()

        assert statuses(attempt, hold) == ("succeeded", "consumed")
        assert Booking.objects.filter(hold=hold, status="confirmed").exists()
        assert "1 booked" in output

    def test_expired_payment_frees_the_locker(self, hold: Hold, sumup: SumUpAnswers) -> None:
        attempt = paying(hold, sumup, PaymentStatus.CLOSED)
        past_deadline(hold)

        assert "1 closed" in reconcile()
        assert statuses(attempt, hold) == ("failed", "expired")

    @pytest.mark.parametrize("status", [PaymentStatus.OPEN, PaymentStatus.DECLINED])
    def test_payable_payment_keeps_its_locker(self, hold: Hold, sumup: SumUpAnswers, status: PaymentStatus) -> None:
        attempt = paying(hold, sumup, status)
        past_deadline(hold)

        assert "1 still open" in reconcile()
        assert statuses(attempt, hold) == ("pending", "active")

    @pytest.mark.parametrize("status", ["created", "unknown"])
    def test_attempt_without_a_payment_link_closes_after_the_deadline_without_asking_sumup(
        self, hold: Hold, sumup: SumUpAnswers, status: str,
    ) -> None:
        attempt = PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status=status)
        past_deadline(hold)

        reconcile()

        assert statuses(attempt, hold) == ("failed", "expired")
        assert sumup.reads == []

    def test_attempt_without_a_payment_link_stays_open_before_the_deadline(self, hold: Hold, sumup: SumUpAnswers) -> None:
        attempt = PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="unknown")

        reconcile()

        assert statuses(attempt, hold) == ("unknown", "active")
        assert sumup.reads == []

    def test_unanswered_payment_is_retried_next_run_and_others_still_settle(
        self, hold: Hold, other_hold: Hold, sumup: SumUpAnswers,
    ) -> None:
        unanswered = paying(hold, sumup, ProviderUnavailable("timeout"))
        paid = paying(other_hold, sumup, PaymentStatus.PAID)

        output = reconcile()

        assert statuses(unanswered, hold) == ("pending", "active")
        assert statuses(paid, other_hold) == ("succeeded", "consumed")
        assert "1 unanswered" in output

    def test_settled_attempts_are_not_asked_again(self, hold: Hold, sumup: SumUpAnswers) -> None:
        paying(hold, sumup, PaymentStatus.PAID)
        reconcile()
        sumup.reads.clear()

        assert reconcile().startswith("Checked 0 open payment attempts")
        assert sumup.reads == []

