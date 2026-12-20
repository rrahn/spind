import io
from datetime import date, timedelta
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
    LockerSlot,
    Placement,
    Pupil,
    School,
    SchoolYear,
    User,
)

pytestmark = pytest.mark.django_db


def book(placement, locker, year, status=Booking.Status.CONFIRMED):
    slot = LockerSlot.objects.create(locker=locker, school_year=year)
    hold = Hold.objects.create(slot=slot, placement=placement, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
    return Booking.objects.create(slot=slot, placement=placement, hold=hold, status=status, amount_cents=2000, currency="EUR")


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


def test_released_year_offers_booking_per_placed_child(client, inventory):
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is True and data["release"]["school_year"] == "2027/28"
    [child] = data["children"]
    assert child == {
        "id": str(inventory["pupil"].pk), "first_name": "Synthetic", "last_name": "Pupil",
        "class_label": "7A", "classroom": "101", "can_book": True,
    }


def test_child_without_placement_in_released_year_cannot_book(client, inventory, guardian):
    Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Unplaced", last_name="Child")
    children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
    assert children["Unplaced"]["can_book"] is False and children["Unplaced"]["class_label"] is None


class TestOverviewChildClass:
    def test_child_added_with_class_shows_that_class(self, client, inventory):
        response = client.post(
            "/api/v1/pupils", {"first_name": "New", "last_name": "Child", "class_id": str(inventory["group"].pk)},
            content_type="application/json",
        )
        assert response.status_code == 200
        children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
        assert (children["New"]["class_label"], children["New"]["classroom"]) == ("7A", "101")

    def test_class_assigned_through_placement_shows_that_class(self, client, inventory):
        pupil = client.post(
            "/api/v1/pupils", {"first_name": "New", "last_name": "Child"}, content_type="application/json",
        ).json()
        response = client.post(
            f"/api/v1/pupils/{pupil['id']}/placements", {"class_group_id": str(inventory["group"].pk)},
            content_type="application/json",
        )
        assert response.status_code == 200
        children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
        assert (children["New"]["class_label"], children["New"]["classroom"]) == ("7A", "101")

    def test_placement_in_an_earlier_year_keeps_the_newer_class(self, client, inventory):
        earlier = SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now(), price_cents=2000,
        )
        earlier_class = ClassGroup.objects.create(school_year=earlier, label="6A", classroom=inventory["room"])
        response = client.post(
            f"/api/v1/pupils/{inventory['pupil'].pk}/placements", {"class_group_id": str(earlier_class.pk)},
            content_type="application/json",
        )
        assert response.status_code == 200
        children = {c["first_name"]: c for c in client.get("/api/v1/overview").json()["children"]}
        assert children["Synthetic"]["class_label"] == "7A"


def test_closed_release_hides_booking_but_keeps_bookings(client, inventory):
    book(inventory["placement"], inventory["locker"], inventory["year"])
    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is False
    assert data["children"][0]["can_book"] is False
    assert [b["locker"] for b in data["current_bookings"]] == ["1-01"]


def test_release_has_no_deadline_until_withdrawn(client, inventory):
    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_opens=timezone.now() - timedelta(days=400))
    data = client.get("/api/v1/overview").json()
    assert data["release"] == {"open": True, "school_year": "2027/28"}
    assert data["children"][0]["can_book"] is True
    assert client.post(
        "/api/v1/holds", {"placement_id": str(inventory["placement"].pk), "locker_id": str(inventory["locker"].pk)},
        content_type="application/json",
    ).status_code == 200


def test_bookings_split_into_current_and_past(client, inventory):
    current = book(inventory["placement"], inventory["locker"], inventory["year"])
    old_year = past_year(inventory["school"])
    old_group = ClassGroup.objects.create(school_year=old_year, label="6A", classroom=inventory["room"])
    old_placement = Placement.objects.create(pupil=inventory["pupil"], class_group=old_group, school_year=old_year)
    book(old_placement, inventory["locker"], old_year, status=Booking.Status.ENDED)
    data = client.get("/api/v1/overview").json()
    assert [b["id"] for b in data["current_bookings"]] == [str(current.pk)]
    assert data["current_bookings"][0] | {"booked_at": None} == {
        "id": str(current.pk), "pupil_id": str(inventory["pupil"].pk), "child_name": "Synthetic Pupil",
        "locker": "1-01", "location": "Ground", "classroom": "101", "school_year": "2027/28",
        "status": "confirmed", "booked_at": None,
    }
    assert [(b["school_year"], b["status"]) for b in data["past_bookings"]] == [("2025/26", "ended")]
    assert data["children"][0]["can_book"] is False


def test_unpaid_booking_is_not_shown(client, inventory):
    book(inventory["placement"], inventory["locker"], inventory["year"], status=Booking.Status.PENDING)
    data = client.get("/api/v1/overview").json()
    assert data["current_bookings"] == []
    assert data["past_bookings"] == []
    assert data["children"][0]["can_book"] is True


def test_releasing_next_year_moves_running_year_to_history(client, inventory):
    running = SchoolYear.objects.create(
        school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
        booking_opens=timezone.now() - timedelta(days=300), price_cents=2000,
    )
    group = ClassGroup.objects.create(school_year=running, label="6A", classroom=inventory["room"])
    placement = Placement.objects.create(pupil=inventory["pupil"], class_group=group, school_year=running)
    book(placement, inventory["locker"], running)

    data = client.get("/api/v1/overview").json()
    assert data["release"]["school_year"] == "2027/28"
    assert data["current_bookings"] == []
    assert [b["school_year"] for b in data["past_bookings"]] == ["2026/27"]
    assert data["children"][0]["can_book"] is True

    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
    data = client.get("/api/v1/overview").json()
    assert [b["school_year"] for b in data["current_bookings"]] == ["2026/27"]
    assert data["past_bookings"] == []
    assert data["children"][0]["can_book"] is False


def test_withdrawn_release_keeps_one_current_year(client, inventory):
    running = SchoolYear.objects.create(
        school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
        booking_opens=timezone.now() - timedelta(days=300), price_cents=2000,
    )
    group = ClassGroup.objects.create(school_year=running, label="6A", classroom=inventory["room"])
    placement = Placement.objects.create(pupil=inventory["pupil"], class_group=group, school_year=running)
    other_locker = Locker.objects.create(unit=inventory["locker"].unit, compartment=2)
    book(placement, other_locker, running)
    book(inventory["placement"], inventory["locker"], inventory["year"])

    SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
    data = client.get("/api/v1/overview").json()
    assert [b["school_year"] for b in data["current_bookings"]] == ["2026/27"]
    assert [b["school_year"] for b in data["past_bookings"]] == ["2027/28"]


def test_overview_never_shows_other_guardians_data(inventory, other_guardian):
    book(inventory["placement"], inventory["locker"], inventory["year"])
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


def test_dashboard_seed_is_idempotent_and_bookable():
    for _ in range(2):
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    client = Client()
    client.force_login(User.objects.get(email="verified-parent@example.invalid"))
    data = client.get("/api/v1/overview").json()
    assert data["release"]["open"] is True
    assert [(c["first_name"], c["can_book"]) for c in data["children"]] == [("Jonas", True), ("Mila", False)]
    assert [b["child_name"] for b in data["current_bookings"]] == ["Mila Beispiel"]
    assert {b["school_year"] for b in data["current_bookings"]} == {data["release"]["school_year"]}
    assert len(data["past_bookings"]) == 2


def test_dashboard_seed_reruns_after_rollover():
    call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    next_year = timezone.localdate().replace(day=1) + timedelta(days=366)
    with patch("django.utils.timezone.localdate", return_value=next_year):
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())
    mila = Pupil.objects.get(first_name="Mila")
    assert all(
        Booking.objects.filter(placement=placement, status=Booking.Status.CONFIRMED).count() <= 1
        for placement in Placement.objects.filter(pupil=mila)
    )
