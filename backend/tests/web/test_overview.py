import io
from datetime import date, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from allauth.account.models import EmailAddress
from django.core.management import call_command
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import (
    Booking,
    ClassGroup,
    Hold,
    Locker,
    LockerCodeChangeStatus,
    LockerSlot,
    LockerUnit,
    PaymentAttempt,
    Pupil,
    School,
    SchoolYear,
    SupportTicket,
    User,
)

pytestmark = pytest.mark.django_db


def book(pupil, locker, year, class_label="7A", status=Booking.Status.CONFIRMED):
    slot = LockerSlot.objects.create(locker=locker, school_year=year)
    claim = {"slot": slot, "pupil": pupil, "school_year": year, "class_label": class_label}
    hold = Hold.objects.create(**claim, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
    return Booking.objects.create(**claim, hold=hold, status=status, amount_cents=2000, currency="EUR")


def past_year(school):
    return SchoolYear.objects.create(
        school=school, label="2025/26", access_starts=date(2025, 8, 1), access_ends=date(2026, 8, 1),
        booking_opens=timezone.now() - timedelta(days=500),
        price_cents=2000,
    )


def test_overview_requires_verified_guardian(guardian):
    assert Client().get("/api/v1/overview").status_code == 401
    EmailAddress.objects.filter(user=guardian).update(verified=False)
    client = Client()
    client.force_login(guardian)
    assert client.get("/api/v1/overview").status_code == 403


def test_new_guardian_sees_empty_overview(client, guardian):
    data = client.get("/api/v1/overview").json()
    assert data["guardian"]["email"] == guardian.email
    assert data["children"] == [] and data["current_bookings"] == [] and data["past_bookings"] == []
    assert data["release"] == {"open": False, "school_year": None}


def test_released_year_offers_booking_per_child_in_a_class_of_that_year(client, inventory):
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is True and data["release"]["school_year"] == "2027/28"
    [child] = data["children"]
    assert child == {
        "id": str(inventory["pupil"].pk), "first_name": "Synthetic", "last_name": "Pupil",
        "class_id": str(inventory["group"].pk), "class_label": "7A", "classroom": "101", "can_book": True,
    }


def test_child_with_unknown_class_cannot_book(client, inventory, guardian):
    Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Unplaced", last_name="Child")
    children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
    assert children["Unplaced"]["can_book"] is False and children["Unplaced"]["class_label"] is None
    assert children["Unplaced"]["class_id"] is None


def test_child_in_a_class_of_another_year_cannot_book(client, inventory, guardian):
    running = past_year(inventory["school"])
    old_class = ClassGroup.objects.create(school_year=running, label="6A", classroom=inventory["room"])
    Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Old", last_name="Class", current_class=old_class)
    children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
    assert (children["Old"]["class_label"], children["Old"]["can_book"]) == ("6A", False)


def test_history_keeps_the_class_booked_with(client, inventory):
    book(inventory["pupil"], inventory["locker"], inventory["year"])
    other_class = ClassGroup.objects.create(school_year=inventory["year"], label="7B", classroom=inventory["room"])
    Pupil.objects.filter(pk=inventory["pupil"].pk).update(current_class=other_class)
    [booking] = client.get("/api/v1/overview").json()["current_bookings"]
    assert booking["class_label"] == "7A"


class TestOverviewChildClass:
    def test_child_added_with_class_shows_that_class(self, client, inventory):
        response = client.post(
            "/api/v1/pupils", {"first_name": "New", "last_name": "Child", "class_id": str(inventory["group"].pk)},
            content_type="application/json",
        )
        assert response.status_code == 200
        children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
        assert (children["New"]["class_label"], children["New"]["classroom"]) == ("7A", "101")

def test_closed_release_hides_booking_but_keeps_bookings(client, inventory):
    book(inventory["pupil"], inventory["locker"], inventory["year"])
    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is False
    assert data["children"][0]["can_book"] is False
    assert [b["locker"] for b in data["current_bookings"]] == ["001-01"]


def test_release_has_no_deadline_until_withdrawn(client, inventory):
    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_opens=timezone.now() - timedelta(days=400))
    data = client.get("/api/v1/overview").json()
    assert data["release"] == {"open": True, "school_year": "2027/28"}
    assert data["children"][0]["can_book"] is True
    assert client.post(
        "/api/v1/holds", {"pupil_id": str(inventory["pupil"].pk), "locker_id": str(inventory["locker"].pk)},
        content_type="application/json",
    ).status_code == 200


class TestBookingHistory:
    def test_bookings_split_into_current_and_past(self, client: Client, inventory: dict[str, Any]) -> None:
        current = book(inventory["pupil"], inventory["locker"], inventory["year"])
        old_year = past_year(inventory["school"])
        book(inventory["pupil"], inventory["locker"], old_year, class_label="6A")
        data = client.get("/api/v1/overview").json()
        assert [b["id"] for b in data["current_bookings"]] == [str(current.pk)]
        assert data["current_bookings"][0] | {"booked_at": None} == {
            "id": str(current.pk), "pupil_id": str(inventory["pupil"].pk), "child_name": "Synthetic Pupil",
            "locker": "001-01", "location": "Ground", "class_label": "7A", "school_year": "2027/28",
            "status": "confirmed", "booked_at": None, "code_status": None,
        }
        assert [(b["school_year"], b["class_label"], b["status"]) for b in data["past_bookings"]] == [
            ("2025/26", "6A", "ended"),
        ]
        assert data["children"][0]["can_book"] is False

    @pytest.mark.parametrize("code_status", ["pending", "ready", "error"])
    def test_current_booking_shows_its_code_status_but_a_past_one_does_not(
        self, client: Client, inventory: dict[str, Any], code_status: str,
    ) -> None:
        book(inventory["pupil"], inventory["locker"], inventory["year"])
        book(inventory["pupil"], inventory["locker"], past_year(inventory["school"]), class_label="6A")
        LockerCodeChangeStatus.objects.create(
            locker=inventory["locker"], status=code_status, error_message="staff only", started_at=timezone.now(),
        )

        data = client.get("/api/v1/overview").json()

        assert [b["code_status"] for b in data["current_bookings"]] == [code_status]
        assert [b["code_status"] for b in data["past_bookings"]] == [None]
        assert "staff only" not in str(data)

    @staticmethod
    def running_year(school: School, access_ends: date) -> SchoolYear:
        return SchoolYear.objects.create(
            school=school, label="2026/27", access_starts=access_ends - timedelta(days=365), access_ends=access_ends,
            booking_opens=timezone.now() - timedelta(days=400), price_cents=2000,
        )

    def test_running_booking_stays_current_when_next_year_is_released(
        self, client: Client, inventory: dict[str, Any],
    ) -> None:
        running = self.running_year(inventory["school"], timezone.now().date() + timedelta(days=30))
        book(inventory["pupil"], inventory["locker"], running, class_label="6A")

        data = client.get("/api/v1/overview").json()
        assert data["release"]["school_year"] == "2027/28"
        assert [(b["school_year"], b["status"]) for b in data["current_bookings"]] == [("2026/27", "confirmed")]
        assert data["past_bookings"] == []
        assert data["children"][0]["can_book"] is True

    @pytest.mark.parametrize("release_open", [True, False])
    def test_running_and_released_year_are_both_current(
        self, client: Client, inventory: dict[str, Any], release_open: bool,
    ) -> None:
        running = self.running_year(inventory["school"], timezone.now().date() + timedelta(days=30))
        other_locker = Locker.objects.create(unit=inventory["locker"].unit, compartment=2)
        book(inventory["pupil"], other_locker, running, class_label="6A")
        book(inventory["pupil"], inventory["locker"], inventory["year"])
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=release_open)

        data = client.get("/api/v1/overview").json()
        assert data["release"]["open"] is release_open
        assert [b["school_year"] for b in data["current_bookings"]] == ["2027/28", "2026/27"]
        assert data["past_bookings"] == []
        assert data["children"][0]["can_book"] is False

    @pytest.mark.parametrize(("days_left", "current"), [(1, True), (0, False), (-1, False)])
    def test_confirmed_booking_ends_once_access_ends(
        self, client: Client, inventory: dict[str, Any], days_left: int, current: bool,
    ) -> None:
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
        running = self.running_year(inventory["school"], timezone.now().date() + timedelta(days=days_left))
        book(inventory["pupil"], inventory["locker"], running, class_label="6A")

        data = client.get("/api/v1/overview").json()
        statuses = [("current", "confirmed")] if current else [("past", "ended")]
        assert [("current", b["status"]) for b in data["current_bookings"]] + [
            ("past", b["status"]) for b in data["past_bookings"]
        ] == statuses

    @pytest.mark.parametrize("status", [Booking.Status.CANCELLED, Booking.Status.REVOKED])
    def test_withdrawn_booking_of_running_year_is_past_with_its_status(
        self, client: Client, inventory: dict[str, Any], status: Booking.Status,
    ) -> None:
        running = self.running_year(inventory["school"], timezone.now().date() + timedelta(days=30))
        book(inventory["pupil"], inventory["locker"], running, class_label="6A", status=status)

        data = client.get("/api/v1/overview").json()
        assert data["current_bookings"] == []
        assert [b["status"] for b in data["past_bookings"]] == [status.value]


def test_overview_never_shows_other_guardians_data(inventory, other_guardian):
    book(inventory["pupil"], inventory["locker"], inventory["year"])
    other = Client()
    other.force_login(other_guardian)
    data = other.get("/api/v1/overview").json()
    assert data["children"] == [] and data["current_bookings"] == [] and data["past_bookings"] == []
    assert data["release"]["open"] is True


def test_release_follows_configured_school(client, inventory, settings):
    School.objects.create(name="Second school", slug="second-school")
    assert client.get("/api/v1/overview").json()["release"]["open"] is False
    settings.GUARDIAN_SCHOOL_SLUG = "example-school"
    assert client.get("/api/v1/overview").json()["release"]["school_year"] == "2027/28"
    settings.GUARDIAN_SCHOOL_SLUG = "second-school"
    assert client.get("/api/v1/overview").json()["release"]["open"] is False


def test_dashboard_seed_is_idempotent_and_bookable() -> None:
    for _ in range(2):
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    client = Client()
    client.force_login(User.objects.get(email="verified-parent@example.invalid"))
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is True
    assert [(c["first_name"], c["can_book"]) for c in data["children"]] == [("Jonas", True), ("Mila", False)]
    assert [b["child_name"] for b in data["current_bookings"]] == ["Mila Beispiel", "Mila Beispiel"]
    assert data["current_bookings"][0]["school_year"] == data["release"]["school_year"]
    assert [b["status"] for b in data["past_bookings"]] == ["ended"]


def test_dashboard_seed_reruns_after_rollover():
    call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    next_year = timezone.localdate().replace(day=1) + timedelta(days=366)
    with patch("django.utils.timezone.localdate", return_value=next_year):
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    mila = Pupil.objects.get(first_name="Mila")
    assert all(
        Booking.objects.filter(pupil=mila, school_year=year, status=Booking.Status.CONFIRMED).count() <= 1
        for year in SchoolYear.objects.filter(school=mila.school)
    )


class TestDashboardSeedRerun:
    @pytest.fixture
    def upcoming(self):
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())
        return Booking.objects.get(
            pupil__first_name="Mila", slot__locker__unit__number=101, slot__locker__compartment=3,
        ).school_year

    def test_keeps_a_guardian_booking_on_a_compartment_the_neighbours_would_take(self, upcoming):
        neighbour_booking = Booking.objects.get(pupil__first_name="Nachbarkind 1", school_year=upcoming)
        slot, hold = neighbour_booking.slot, neighbour_booking.hold
        neighbour_booking.delete()
        hold.delete()
        jonas = Pupil.objects.get(first_name="Jonas")
        claim = {"slot": slot, "pupil": jonas, "school_year": upcoming, "class_label": "6A"}
        jonas_hold = Hold.objects.create(**claim, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
        Booking.objects.create(**claim, hold=jonas_hold, status=Booking.Status.CONFIRMED, amount_cents=2000, currency="EUR")

        call_command("seed_dashboard_scenarios", stdout=io.StringIO())

        assert Booking.objects.get(slot=slot, status=Booking.Status.CONFIRMED).pupil == jonas

    def test_leaves_a_compartment_a_guardian_is_reserving_to_them(self, upcoming):
        neighbour_booking = Booking.objects.get(pupil__first_name="Nachbarkind 1", school_year=upcoming)
        slot, hold = neighbour_booking.slot, neighbour_booking.hold
        neighbour_booking.delete()
        hold.delete()
        jonas = Pupil.objects.get(first_name="Jonas")
        Hold.objects.create(
            slot=slot, pupil=jonas, school_year=upcoming, class_label="6A",
            expires_at=timezone.now() + timedelta(minutes=30), status=Hold.Status.ACTIVE,
        )

        call_command("seed_dashboard_scenarios", stdout=io.StringIO())

        assert not Booking.objects.filter(slot=slot, status=Booking.Status.CONFIRMED).exists()

    def test_removes_only_stale_units_with_everything_that_references_them(self, upcoming, inventory):
        retained = LockerUnit.objects.get(floor__school=upcoming.school, number=1)
        stale = LockerUnit.objects.create(floor=retained.floor, number=999)
        stale_locker = Locker.objects.create(unit=stale, compartment=1)
        code_change = LockerCodeChangeStatus.objects.create(locker=stale_locker, status="ready", started_at=timezone.now())
        slot = LockerSlot.objects.create(locker=stale_locker, school_year=upcoming)
        pupil = Pupil.objects.create(guardian=inventory["pupil"].guardian, school=upcoming.school, first_name="Stale", last_name="Beispiel")
        claim = {"slot": slot, "pupil": pupil, "school_year": upcoming, "class_label": "6A"}
        hold = Hold.objects.create(**claim, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
        payment = PaymentAttempt.objects.create(hold=hold, provider="demo", amount_cents=2000, currency="EUR")
        booking = Booking.objects.create(**claim, hold=hold, status=Booking.Status.CONFIRMED, amount_cents=2000, currency="EUR")
        ticket = SupportTicket.objects.create(booking=booking, opened_by=inventory["pupil"].guardian, message="Stuck")

        for _ in range(2):
            call_command("seed_dashboard_scenarios", stdout=io.StringIO())

        for model, pk in [
            (LockerUnit, stale.pk), (LockerSlot, slot.pk), (Hold, hold.pk), (PaymentAttempt, payment.pk),
            (Booking, booking.pk), (SupportTicket, ticket.pk),
            (LockerCodeChangeStatus, code_change.pk),
        ]:
            assert not model.objects.filter(pk=pk).exists()
        assert LockerUnit.objects.filter(pk=retained.pk).exists()
        assert Locker.objects.filter(pk=inventory["locker"].pk).exists()
        assert Booking.objects.filter(pupil__first_name="Mila", school_year=upcoming, status=Booking.Status.CONFIRMED).exists()
