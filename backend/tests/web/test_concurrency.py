import json
import time
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import date, timedelta
from threading import Barrier, Event

import pytest
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.test import Client
from django.utils import timezone
from ninja.errors import HttpError

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.models import (
    Booking,
    ClassGroup,
    Hold,
    Locker,
    LockerCodeChangeStatus,
    PaymentAttempt,
    Pupil,
    School,
    SchoolYear,
    User,
)
from locker_tools.web.booking.payments import PaymentOutcome, PaymentResult, PaymentStatus, check_payment
from locker_tools.web.booking.services import acquire_hold
from locker_tools.web.code_simulator.models import SimulatedLock

pytestmark = pytest.mark.django_db(transaction=True)


def contenders(claims):
    barrier = Barrier(len(claims))

    def claim(pair):
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            try:
                return acquire_hold(*pair).pk
            except HttpError as error:
                return error.status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=len(claims)) as executor:
        return list(executor.map(claim, claims))


def test_many_clients_one_locker(inventory, guardian):
    assert connection.vendor == "postgresql"
    claims = []
    for number in range(6):
        owner = User.objects.create_user(username=f"contender-{number}", email=f"contender-{number}@example.invalid")
        pupil = Pupil.objects.create(
            guardian=owner, school=inventory["school"], first_name="Synthetic", last_name=f"Child {number}", current_class=inventory["group"],
        )
        claims.append((owner, pupil.pk, inventory["locker"].pk))
    outcomes = contenders(claims)
    assert outcomes.count(409) == 5
    assert Hold.objects.filter(status="active").count() == 1


def test_one_pupil_two_concurrent_lockers(inventory, guardian):
    other = Locker.objects.create(unit=inventory["unit"], compartment=2)
    outcomes = contenders([(guardian, inventory["pupil"].pk, locker.pk) for locker in [inventory["locker"], other]])
    assert outcomes.count(409) == 1
    assert Hold.objects.filter(status="active", pupil=inventory["pupil"]).count() == 1


def test_clearing_class_does_not_wait_for_school_lock(inventory, guardian):
    school_locked, release_school = Event(), Event()

    def lock_school():
        close_old_connections()
        try:
            with transaction.atomic():
                School.objects.select_for_update().get(pk=inventory["school"].pk)
                school_locked.set()
                release_school.wait(timeout=10)
        finally:
            connection.close()

    def clear_class():
        close_old_connections()
        try:
            client = Client()
            client.force_login(guardian)
            pupil = inventory["pupil"]
            return client.put(
                f"/api/v1/pupils/{pupil.pk}",
                data=json.dumps({"first_name": pupil.first_name, "last_name": pupil.last_name, "class_id": None}),
                content_type="application/json",
            )
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        lock_future = executor.submit(lock_school)
        assert school_locked.wait(timeout=10)
        clear_future = executor.submit(clear_class)
        try:
            completed = wait([clear_future], timeout=2).done
        finally:
            release_school.set()

        assert completed, "Clearing a class should not wait for a lock on the school row."
        assert clear_future.result(timeout=10).status_code == 200
        lock_future.result(timeout=10)


def test_concurrent_retry_preserves_deadline(inventory, guardian):
    outcomes = contenders([(guardian, inventory["pupil"].pk, inventory["locker"].pk)] * 4)
    assert len(set(outcomes)) == 1
    assert Hold.objects.filter(status="active").count() == 1


def test_paid_booking_not_displaced_by_expired_hold(inventory, guardian):
    held = acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
    held.status = Hold.Status.CONSUMED
    held.expires_at = timezone.now() - timedelta(minutes=1)
    held.save()
    booking = Booking.objects.create(
        slot=held.slot, pupil=held.pupil, school_year=held.school_year, class_label=held.class_label, hold=held,
        amount_cents=2000, currency="EUR", status=Booking.Status.CONFIRMED,
    )
    with pytest.raises(HttpError, match="already booked"):
        acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
    booking.refresh_from_db()
    assert booking.status == Booking.Status.CONFIRMED


def test_hold_expiring_while_waiting_for_the_pupil_is_not_returned(inventory, guardian):
    expiring = acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
    Hold.objects.filter(pk=expiring.pk).update(expires_at=timezone.now() + timedelta(seconds=1))
    pupil_locked = Event()

    def block_pupil():
        close_old_connections()
        try:
            with transaction.atomic():
                Pupil.objects.select_for_update().get(pk=inventory["pupil"].pk)
                pupil_locked.set()
                time.sleep(2)
        finally:
            connection.close()

    def retry():
        close_old_connections()
        try:
            pupil_locked.wait(timeout=10)
            return acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk).pk
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        executor.submit(block_pupil)
        assert executor.submit(retry).result(timeout=30) != expiring.pk
    assert Hold.objects.get(pk=expiring.pk).status == Hold.Status.EXPIRED


class TestPaymentCheckLocking:
    def test_concurrent_checks_of_a_paid_checkout_create_one_booking_with_one_fresh_code(self, inventory, guardian, monkeypatch):
        Locker.objects.filter(pk=inventory["locker"].pk).update(code_system="SimulatorCodeSystem", lock_ref="sim-1")
        code_systems().get("SimulatorCodeSystem").provision_lock("sim-1")
        hold = acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
        attempt = PaymentAttempt.objects.create(
            hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending", provider_reference="paid-checkout",
        )
        paid = PaymentResult(
            id="paid-checkout", reference=str(attempt.pk), status=PaymentStatus.PAID, amount_cents=2000, currency="EUR",
        )

        class PaidProvider:
            name = "paid"

            def payment_result(self, payment_id):
                return paid

        barrier = Barrier(4)

        def check(_):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return check_payment(guardian, attempt.pk, PaidProvider).outcome
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=4) as executor:
            outcomes = list(executor.map(check, range(4)))

        assert outcomes == [PaymentOutcome.BOOKED] * 4
        assert Booking.objects.filter(hold=hold, status="confirmed").count() == 1
        assert LockerCodeChangeStatus.objects.get(locker=inventory["locker"]).status == "ready"
        assert SimulatedLock.objects.get(lock_ref="sim-1").generation == 1


    def test_confirmation_waiting_for_the_pupil_does_not_hold_the_hold(self, inventory, guardian):
        # Holding a locker locks the pupil before the locker, and staff lock the locker before its holds,
        # so confirming must take the pupil before the hold.
        hold = acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
        attempt = PaymentAttempt.objects.create(
            hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending", provider_reference="paid-checkout",
        )
        paid = PaymentResult(
            id="paid-checkout", reference=str(attempt.pk), status=PaymentStatus.PAID, amount_cents=2000, currency="EUR",
        )

        class PaidProvider:
            name = "paid"

            def payment_result(self, payment_id):
                return paid

        pupil_locked, release_pupil = Event(), Event()

        def lock_pupil():
            close_old_connections()
            try:
                with transaction.atomic():
                    Pupil.objects.select_for_update().get(pk=inventory["pupil"].pk)
                    pupil_locked.set()
                    release_pupil.wait(timeout=10)
            finally:
                connection.close()

        def confirm():
            close_old_connections()
            try:
                pupil_locked.wait(timeout=10)
                return check_payment(guardian, attempt.pk, PaidProvider).outcome
            finally:
                connection.close()

        def hold_is_free():
            close_old_connections()
            try:
                with transaction.atomic():
                    Hold.objects.select_for_update(nowait=True).get(pk=hold.pk)
                return True
            except DatabaseError:
                return False
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=3) as executor:
            locking = executor.submit(lock_pupil)
            confirming = executor.submit(confirm)
            pupil_locked.wait(timeout=10)
            time.sleep(0.3)
            free = executor.submit(hold_is_free).result(timeout=10)
            release_pupil.set()
            locking.result(timeout=10)
            outcome = confirming.result(timeout=10)

        assert free
        assert outcome == PaymentOutcome.BOOKED


class TestLockerConditionLocking:
    def test_staff_wait_for_a_checkout_opening_at_the_hold_deadline(self, inventory, guardian):
        hold = acquire_hold(guardian, inventory["pupil"].pk, inventory["locker"].pk)
        guardian.is_staff = True
        guardian.save()
        # open_attempt checked the deadline under the hold lock just before it passed, and commits after it.
        Hold.objects.filter(pk=hold.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        hold_locked, staff_answered = Event(), Event()

        def open_checkout_at_the_deadline():
            close_old_connections()
            try:
                with transaction.atomic():
                    Hold.objects.select_for_update().get(pk=hold.pk)
                    PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR")
                    hold_locked.set()
                    # Unless staff wait for the hold lock, they answer before this commits.
                    staff_answered.wait(timeout=2)
            finally:
                connection.close()

        def take_out_of_service():
            close_old_connections()
            try:
                hold_locked.wait(timeout=10)
                client = Client()
                client.force_login(guardian)
                return client.patch(
                    f"/api/v1/lockers/{inventory['locker'].pk}/condition", data=json.dumps({"serviceable": False}),
                    content_type="application/json",
                ).status_code
            finally:
                staff_answered.set()
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            opening = executor.submit(open_checkout_at_the_deadline)
            status = executor.submit(take_out_of_service).result(timeout=20)
            opening.result(timeout=20)

        assert status == 409
        assert Locker.objects.get(pk=inventory["locker"].pk).serviceable


class TestReleaseLocking:
    @pytest.fixture
    def staff(self, guardian, inventory):
        guardian.is_staff = True
        guardian.save()
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
        return guardian

    @pytest.fixture
    def moving_pupil(self, inventory, guardian):
        previous = SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now() - timedelta(days=400), price_cents=2000,
        )
        sixth = ClassGroup.objects.create(school_year=previous, label="6A", classroom=inventory["room"])
        return Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Moving", last_name="Pupil", current_class=sixth)

    @staticmethod
    def release(user, year):
        close_old_connections()
        try:
            client = Client()
            client.force_login(user)
            path = f"/api/v1/school-years/{year.pk}/booking-window"
            return client.patch(path, data=json.dumps({"enabled": True}), content_type="application/json").status_code
        finally:
            connection.close()

    def test_class_edit_waiting_for_the_school_does_not_hold_the_pupil(self, inventory, guardian, moving_pupil):
        # A release locks the school before the pupils, so a class edit must take the locks in the same order.
        school_locked, release_school = Event(), Event()

        def lock_school():
            close_old_connections()
            try:
                with transaction.atomic():
                    School.objects.select_for_update().get(pk=inventory["school"].pk)
                    school_locked.set()
                    release_school.wait(timeout=10)
            finally:
                connection.close()

        def edit_class():
            close_old_connections()
            try:
                client = Client()
                client.force_login(guardian)
                return client.put(
                    f"/api/v1/pupils/{moving_pupil.pk}",
                    data=json.dumps({"first_name": "Moving", "last_name": "Pupil", "class_id": str(inventory["group"].pk)}),
                    content_type="application/json",
                ).status_code
            finally:
                connection.close()

        def pupil_is_free():
            close_old_connections()
            try:
                with transaction.atomic():
                    Pupil.objects.select_for_update(nowait=True).get(pk=moving_pupil.pk)
                return True
            except DatabaseError:
                return False
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=3) as executor:
            locker = executor.submit(lock_school)
            assert school_locked.wait(timeout=10)
            edited = executor.submit(edit_class)
            time.sleep(0.5)
            try:
                free = executor.submit(pupil_is_free).result(timeout=10)
            finally:
                release_school.set()
            assert (free, edited.result(timeout=30)) == (True, 200)
            locker.result(timeout=10)
