import json
from datetime import timedelta
from typing import Any

import pytest
from django.test import Client
from django.utils import timezone

from locker_tools.web.booking.models import (
    Booking,
    Classroom,
    Floor,
    Hold,
    Locker,
    LockerSlot,
    LockerUnit,
    Pupil,
    SchoolYear,
    User,
)

pytestmark = pytest.mark.django_db


def claim(pupil: Pupil, locker: Locker, year: SchoolYear, *, booked: bool = False, expires_in: int = 30) -> None:
    slot, _ = LockerSlot.objects.get_or_create(locker=locker, school_year=year)
    data: dict[str, Any] = {"slot": slot, "pupil": pupil, "school_year": year, "class_label": "7A"}
    if booked:
        hold = Hold.objects.create(**data, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
        Booking.objects.create(**data, hold=hold, status=Booking.Status.CONFIRMED, amount_cents=2000, currency="EUR")
    else:
        Hold.objects.create(**data, expires_at=timezone.now() + timedelta(minutes=expires_in))


def other_pupil(inventory: dict[str, Any], other_guardian: User) -> Pupil:
    return Pupil.objects.create(
        guardian=other_guardian, school=inventory["school"], first_name="Other", last_name="Child",
        current_class=inventory["group"],
    )


def map_of(client: Client, pupil: Pupil) -> Any:
    return client.get(f"/api/v1/pupils/{pupil.pk}/locker-map")


def statuses(data: dict[str, Any]) -> dict[int, str]:
    return {c["compartment"]: c["status"] for unit in data["units"] for c in unit["compartments"]}


class TestLockerMap:
    def test_opens_on_the_classroom_and_lists_every_floor_and_room(self, client, inventory):
        upper = Floor.objects.create(school=inventory["school"], label="First", level=1, image_path="/assets/plans/1.svg")
        Classroom.objects.create(floor=upper, label="201", map_x=2500, map_y=1800)
        data = map_of(client, inventory["pupil"]).json()
        assert data["classroom_id"] == str(inventory["room"].pk)
        assert [(f["label"], f["plan"]) for f in data["floors"]] == [("Ground", ""), ("First", "/assets/plans/1.svg")]
        assert [r["label"] for r in data["rooms"]] == ["101", "201"]
        assert data["pupil"]["class_label"] == "7A"
        assert data["school_year"]["price_cents"] == 2000

    def test_includes_normalized_room_and_locker_map_positions(self, client, inventory):
        inventory["room"].map_x = 1250
        inventory["room"].map_y = 5000
        inventory["room"].save(update_fields=["map_x", "map_y"])
        inventory["unit"].x = 7000
        inventory["unit"].y = 6500
        inventory["unit"].save(update_fields=["x", "y"])

        data = map_of(client, inventory["pupil"]).json()

        assert data["rooms"][0]["x"] == 1250
        assert data["rooms"][0]["y"] == 5000
        assert data["units"][0]["x"] == 7000
        assert data["units"][0]["y"] == 6500

    def test_marks_each_compartment_without_revealing_who_claimed_it(self, client, inventory, other_guardian):
        unit = inventory["unit"]
        lockers = {n: Locker.objects.create(unit=unit, compartment=n) for n in range(2, 6)}
        Locker.objects.filter(pk=lockers[4].pk).update(serviceable=False)
        year = inventory["year"]
        claim(other_pupil(inventory, other_guardian), lockers[2], year, booked=True)
        claim(other_pupil(inventory, other_guardian), lockers[3], year)
        claim(other_pupil(inventory, other_guardian), lockers[5], year, expires_in=-1)
        claim(inventory["pupil"], inventory["locker"], year)
        response = map_of(client, inventory["pupil"])
        data = response.json()
        assert statuses(data) == {1: "held_by_pupil", 2: "taken", 3: "taken", 4: "out_of_service", 5: "free"}
        assert data["hold"]["locker_id"] == str(inventory["locker"].pk)
        assert data["hold"]["payment_pending"] is False
        assert "Other" not in response.content.decode() and str(other_guardian.pk) not in response.content.decode()

    def test_suggests_the_closest_free_compartment_and_ranks_the_floor_units_by_distance(self, client, inventory):
        Classroom.objects.filter(pk=inventory["room"].pk).update(map_x=1000, map_y=1000)
        LockerUnit.objects.filter(pk=inventory["unit"].pk).update(x=8000, y=1000)
        near = LockerUnit.objects.create(floor=inventory["floor"], number=2, x=2000, y=1000)
        Locker.objects.create(unit=near, compartment=1, serviceable=False)
        free = Locker.objects.create(unit=near, compartment=2)

        room = map_of(client, inventory["pupil"]).json()["rooms"][0]

        assert room["suggestion"] == {"unit_id": str(near.pk), "locker_id": str(free.pk), "crossed_floor": False}
        assert room["nearby_unit_ids"] == [str(near.pk), str(inventory["unit"].pk)]

    def test_suggests_the_nearest_floor_when_the_classroom_floor_is_full(self, client, inventory, other_guardian):
        claim(other_pupil(inventory, other_guardian), inventory["locker"], inventory["year"], booked=True)
        upper = Floor.objects.create(school=inventory["school"], label="First", level=1)
        far = Floor.objects.create(school=inventory["school"], label="Second", level=2)
        Locker.objects.create(unit=LockerUnit.objects.create(floor=far, number=3), compartment=1)
        upstairs = Locker.objects.create(unit=LockerUnit.objects.create(floor=upper, number=2), compartment=1)

        room = map_of(client, inventory["pupil"]).json()["rooms"][0]

        assert room["suggestion"]["locker_id"] == str(upstairs.pk)
        assert room["suggestion"]["crossed_floor"] is True

    def test_units_without_compartments_are_left_out(self, client, inventory):
        inventory["unit"].floor.lockerunit_set.create(number=2)
        assert [u["number"] for u in map_of(client, inventory["pupil"]).json()["units"]] == [1]

    def test_other_guardians_pupil_is_not_found(self, inventory, other_guardian):
        other = Client()
        other.force_login(other_guardian)
        assert map_of(other, inventory["pupil"]).status_code == 404

    def test_pupil_without_a_class_in_the_released_year_cannot_open_it(self, client, inventory):
        Pupil.objects.filter(pk=inventory["pupil"].pk).update(current_class=None)
        assert map_of(client, inventory["pupil"]).status_code == 409

    def test_pupil_with_a_booking_cannot_open_it(self, client, inventory):
        claim(inventory["pupil"], inventory["locker"], inventory["year"], booked=True)
        assert map_of(client, inventory["pupil"]).status_code == 409

    def test_closed_booking_cannot_open_it(self, client, inventory):
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
        assert map_of(client, inventory["pupil"]).status_code == 409


class TestReservingFromTheMap:
    def test_a_locker_reserved_in_the_meantime_is_rejected_and_then_shown_taken(self, client, inventory, other_guardian):
        assert statuses(map_of(client, inventory["pupil"]).json()) == {1: "free"}
        claim(other_pupil(inventory, other_guardian), inventory["locker"], inventory["year"])
        response = client.post("/api/v1/holds", data=json.dumps({
            "pupil_id": str(inventory["pupil"].pk), "locker_id": str(inventory["locker"].pk),
        }), content_type="application/json")
        assert response.status_code == 409
        assert not Hold.objects.filter(pupil=inventory["pupil"]).exists()
        assert statuses(map_of(client, inventory["pupil"]).json()) == {1: "taken"}
