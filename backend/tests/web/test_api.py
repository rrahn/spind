import json
from datetime import date, timedelta
from uuid import UUID, uuid4

import pytest
from allauth.account.models import EmailAddress
from django.db import IntegrityError, transaction
from django.test import Client, override_settings
from django.urls import Resolver404, resolve, reverse
from django.utils import timezone

from locker_tools.web.booking.models import (
    Booking,
    ClassGroup,
    Classroom,
    Floor,
    Hold,
    Locker,
    LockerSlot,
    PaymentAttempt,
    Pupil,
    School,
    SchoolYear,
    User,
)

pytestmark = pytest.mark.django_db


def post(client, path, data):
    return client.post(path, data=json.dumps(data), content_type="application/json")


def hold(client, inventory, pupil=None):
    return post(client, "/api/v1/holds", {
        "pupil_id": str((pupil or inventory["pupil"]).pk), "locker_id": str(inventory["locker"].pk),
    })


class TestApiVersioning:
    def test_openapi_is_served_under_v1_with_matching_version(self):
        response = Client().get("/api/v1/openapi.json")
        assert response.status_code == 200
        assert response.json()["info"]["version"] == "1"
        assert reverse("api-v1:health") == "/api/v1/health"

    @pytest.mark.parametrize("path", ["/api/health", "/api/openapi.json", "/api/pupils"])
    def test_unversioned_paths_do_not_resolve(self, path):
        with pytest.raises(Resolver404):
            resolve(path)


def test_auth_and_email_required(guardian, inventory):
    assert Client().get("/api/v1/pupils").status_code == 401
    EmailAddress.objects.filter(user=guardian).update(verified=False)
    client = Client()
    client.force_login(guardian)
    assert client.get("/api/v1/pupils").status_code == 403
    assert hold(client, inventory).status_code == 403


def test_password_and_email_constraints(guardian):
    assert guardian.password != "Correct-test-password-523!"
    assert guardian.check_password("Correct-test-password-523!")
    with pytest.raises(IntegrityError), transaction.atomic():
        User.objects.create_user(username="duplicate", email=guardian.email.upper(), password="test")


def test_pupil_persistence_and_ownership(client, inventory, other_guardian):
    response = post(client, "/api/v1/pupils", {
        "first_name": "New", "last_name": "Child", "class_id": str(inventory["group"].pk),
    })
    assert response.status_code == 200
    pupil = Pupil.objects.get(pk=response.json()["id"])
    assert pupil.guardian_id == inventory["pupil"].guardian_id
    assert pupil.current_class_id == inventory["group"].pk
    assert client.get("/api/v1/pupils?limit=1&offset=1").json()["count"] == 2
    other = Client()
    other.force_login(other_guardian)
    assert other.get("/api/v1/pupils").json() == {"items": [], "count": 0}
    assert put_child(other, pupil, inventory["group"].pk).status_code == 404


class TestPlacementRetirement:
    def test_placement_routes_are_gone(self, client, inventory):
        pupil_id = inventory["pupil"].pk
        assert client.get(f"/api/v1/pupils/{pupil_id}/placements").status_code == 404
        assert post(client, f"/api/v1/pupils/{pupil_id}/placements", {"class_group_id": str(inventory["group"].pk)}).status_code == 404


class TestPupilSchool:
    def test_child_is_added_to_the_guardian_school(self, client, inventory):
        response = post(client, "/api/v1/pupils", {"first_name": "New", "last_name": "Child"})
        assert response.status_code == 200
        assert response.json()["school_id"] == str(inventory["school"].pk)

    def test_child_cannot_be_added_without_a_guardian_school(self, client, inventory):
        School.objects.create(name="Second school", slug="second-school")
        response = post(client, "/api/v1/pupils", {"first_name": "New", "last_name": "Child"})
        assert response.status_code == 503
        assert client.get("/api/v1/pupils").json()["count"] == 1


class TestPupilClass:
    def test_child_added_without_class_has_unknown_class(self, client, inventory):
        response = post(client, "/api/v1/pupils", {
            "first_name": "New", "last_name": "Child",
        })
        assert response.status_code == 200
        assert response.json()["current_class"] is None

    def test_child_added_with_class_is_listed_with_that_class(self, client, inventory):
        post(client, "/api/v1/pupils", {
            "first_name": "New", "last_name": "Child",
            "class_id": str(inventory["group"].pk),
        })
        listed = {item["first_name"]: item for item in client.get("/api/v1/pupils").json()["items"]}
        assert listed["New"]["current_class"] == {
            "id": str(inventory["group"].pk), "label": "7A", "school_year_id": str(inventory["year"].pk),
        }

    def test_class_of_another_school_is_rejected(self, client, inventory, settings):
        settings.GUARDIAN_SCHOOL_SLUG = inventory["school"].slug
        other = School.objects.create(name="Other school", slug="other-school")
        year = SchoolYear.objects.create(
            school=other, label="2027/28", access_starts=date(2027, 8, 1), access_ends=date(2028, 8, 1),
            booking_opens=timezone.now(), price_cents=2000,
        )
        room = Classroom.objects.create(floor=Floor.objects.create(school=other, label="Ground", level=0), label="1")
        foreign_class = ClassGroup.objects.create(school_year=year, label="7A", classroom=room)
        response = post(client, "/api/v1/pupils", {
            "first_name": "New", "last_name": "Child",
            "class_id": str(foreign_class.pk),
        })
        assert response.status_code == 422
        assert client.get("/api/v1/pupils").json()["count"] == 1


class TestGuardianPupilClassOptions:
    def test_year_that_has_ended_is_not_offered(self, client, inventory):
        today = timezone.localdate()
        ended = inventory["year"]
        ended.access_starts = today - timedelta(days=400)
        ended.access_ends = today - timedelta(days=35)
        ended.save()

        response = client.get("/api/v1/pupil-class-options")

        assert response.status_code == 200
        assert response.json() == []

    def test_before_next_year_release_offers_current_and_configured_upcoming_years(self, client, inventory):
        today = timezone.localdate()
        current = inventory["year"]
        current.access_starts = today - timedelta(days=200)
        current.access_ends = today + timedelta(days=165)
        current.label = "current"
        current.save()

        previous = SchoolYear.objects.create(
            school=inventory["school"], label="previous",
            access_starts=today - timedelta(days=565), access_ends=today - timedelta(days=200),
            booking_opens=timezone.now(), price_cents=2000,
        )
        ClassGroup.objects.create(school_year=previous, label="6A", classroom=inventory["room"])

        upcoming = SchoolYear.objects.create(
            school=inventory["school"], label="upcoming",
            access_starts=today + timedelta(days=165), access_ends=today + timedelta(days=530),
            booking_opens=timezone.now(), price_cents=2000,
        )
        upcoming_class = ClassGroup.objects.create(
            school_year=upcoming, label="8A", classroom=inventory["room"],
        )

        response = client.get("/api/v1/pupil-class-options")

        assert response.status_code == 200
        assert response.json() == [
            {
                "id": str(current.pk), "label": "current",
                "classes": [{"id": str(inventory["group"].pk), "label": "7A"}],
            },
            {
                "id": str(upcoming.pk), "label": "upcoming",
                "classes": [{"id": str(upcoming_class.pk), "label": "8A"}],
            },
        ]

    def test_after_upcoming_year_release_offers_only_that_year(self, client, inventory):
        today = timezone.localdate()
        current = inventory["year"]
        current.access_starts = today - timedelta(days=200)
        current.access_ends = today + timedelta(days=165)
        current.booking_enabled = False
        current.save()

        upcoming = SchoolYear.objects.create(
            school=inventory["school"], label="upcoming",
            access_starts=today + timedelta(days=165), access_ends=today + timedelta(days=530),
            booking_opens=timezone.now(), booking_enabled=True, price_cents=2000,
        )
        upcoming_class = ClassGroup.objects.create(
            school_year=upcoming, label="8A", classroom=inventory["room"],
        )

        response = client.get("/api/v1/pupil-class-options")

        assert response.status_code == 200
        assert response.json() == [{
            "id": str(upcoming.pk), "label": "upcoming",
            "classes": [{"id": str(upcoming_class.pk), "label": "8A"}],
        }]

    def test_upcoming_year_without_classes_is_not_offered(self, client, inventory):
        today = timezone.localdate()
        upcoming = SchoolYear.objects.create(
            school=inventory["school"], label="upcoming",
            access_starts=today + timedelta(days=365), access_ends=today + timedelta(days=730),
            booking_opens=timezone.now(), price_cents=2000,
        )

        response = client.get("/api/v1/pupil-class-options")

        assert response.status_code == 200
        assert [year["id"] for year in response.json()] == [str(inventory["year"].pk)]
        assert str(upcoming.pk) not in [year["id"] for year in response.json()]

    def test_class_options_require_verified_guardian(self, guardian):
        assert Client().get("/api/v1/pupil-class-options").status_code == 401

        EmailAddress.objects.filter(user=guardian).update(verified=False)
        client = Client()
        client.force_login(guardian)
        assert client.get("/api/v1/pupil-class-options").status_code == 403

    def test_class_options_use_configured_guardian_school(self, client, inventory):
        other = School.objects.create(name="Other school", slug="other-school")
        today = timezone.localdate()
        year = SchoolYear.objects.create(
            school=other, label="other",
            access_starts=today - timedelta(days=200), access_ends=today + timedelta(days=165),
            booking_opens=timezone.now(), price_cents=2000,
        )
        group = ClassGroup.objects.create(school_year=year, label="5A", classroom=inventory["room"])

        with override_settings(GUARDIAN_SCHOOL_SLUG=other.slug):
            response = client.get("/api/v1/pupil-class-options")

        assert response.status_code == 200
        assert response.json() == [{
            "id": str(year.pk), "label": "other",
            "classes": [{"id": str(group.pk), "label": "5A"}],
        }]


class TestPupilClassSelection:
    def test_pupil_cannot_be_created_with_class_from_past_year(self, client, inventory):
        today = timezone.localdate()
        current = inventory["year"]
        current.access_starts = today - timedelta(days=200)
        current.access_ends = today + timedelta(days=165)
        current.save()

        previous = SchoolYear.objects.create(
            school=inventory["school"], label="previous",
            access_starts=today - timedelta(days=565), access_ends=today - timedelta(days=200),
            booking_opens=timezone.now(), price_cents=2000,
        )
        previous_class = ClassGroup.objects.create(
            school_year=previous, label="6A", classroom=inventory["room"],
        )

        response = post(client, "/api/v1/pupils", {
            "first_name": "New", "last_name": "Child",
            "class_id": str(previous_class.pk),
        })

        assert response.status_code == 422
        assert client.get("/api/v1/pupils").json()["count"] == 1


def put_child(client, pupil, class_id, first_name=None, last_name=None):
    return client.put(
        f"/api/v1/pupils/{pupil.pk}",
        data=json.dumps({
            "first_name": pupil.first_name if first_name is None else first_name,
            "last_name": pupil.last_name if last_name is None else last_name,
            "class_id": str(class_id) if class_id else None,
        }),
        content_type="application/json",
    )


class TestEditChild:
    @pytest.fixture(autouse=True)
    def set_inventory_year_relative_to_today(self, inventory):
        today = timezone.localdate()
        inventory["year"].access_starts = today - timedelta(days=200)
        inventory["year"].access_ends = today + timedelta(days=165)
        inventory["year"].save(update_fields=["access_starts", "access_ends"])

    def test_choosing_a_class_lets_the_child_book(self, client, inventory, guardian):
        pupil = Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Unknown", last_name="Class")

        response = put_child(client, pupil, inventory["group"].pk)

        assert response.status_code == 200
        assert response.json()["current_class"] == {
            "id": str(inventory["group"].pk), "label": "7A", "school_year_id": str(inventory["year"].pk),
        }
        children = {child["first_name"]: child for child in client.get("/api/v1/overview").json()["children"]}
        assert (children["Unknown"]["class_label"], children["Unknown"]["can_book"]) == ("7A", True)

    def test_name_and_class_change_in_one_request(self, client, inventory):
        response = put_child(client, inventory["pupil"], None, first_name="Mila", last_name="Neu")

        assert response.status_code == 200
        assert (response.json()["first_name"], response.json()["last_name"]) == ("Mila", "Neu")
        assert response.json()["current_class"] is None
        child = client.get("/api/v1/overview").json()["children"][0]
        assert (child["first_name"], child["last_name"], child["class_id"]) == ("Mila", "Neu", None)

    def test_blank_name_is_rejected_and_nothing_changes(self, client, inventory):
        before = (inventory["pupil"].first_name, inventory["pupil"].last_name)

        assert put_child(client, inventory["pupil"], None, first_name="").status_code == 422
        inventory["pupil"].refresh_from_db()
        assert (inventory["pupil"].first_name, inventory["pupil"].last_name) == before
        assert inventory["pupil"].current_class == inventory["group"]

    def test_class_can_be_reset_to_unknown(self, client, inventory):
        response = put_child(client, inventory["pupil"], None)

        assert response.status_code == 200
        assert response.json()["current_class"] is None
        assert client.get("/api/v1/pupils").json()["items"][0]["current_class"] is None

    def test_child_of_another_guardian_is_not_found(self, inventory, other_guardian):
        other = Client()
        other.force_login(other_guardian)

        assert put_child(other, inventory["pupil"], None).status_code == 404
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class == inventory["group"]

    def test_signed_out_guardian_cannot_change_class(self, inventory):
        assert put_child(Client(), inventory["pupil"], None).status_code == 401
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class == inventory["group"]

    def test_unverified_guardian_cannot_change_class(self, guardian, inventory):
        EmailAddress.objects.filter(user=guardian).update(verified=False)
        unverified = Client()
        unverified.force_login(guardian)

        assert put_child(unverified, inventory["pupil"], None).status_code == 403
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class == inventory["group"]

    def test_class_change_requires_csrf_and_accepts_a_valid_token(self, guardian, inventory):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(guardian)
        pupil = inventory["pupil"]
        path = f"/api/v1/pupils/{pupil.pk}"
        payload = json.dumps({"first_name": pupil.first_name, "last_name": pupil.last_name, "class_id": None})

        rejected = csrf_client.put(path, data=payload, content_type="application/json")
        assert rejected.status_code == 403
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class == inventory["group"]

        assert csrf_client.get("/_allauth/browser/v1/config").status_code == 200
        accepted = csrf_client.put(
            path, data=payload, content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_client.cookies["csrftoken"].value,
        )
        assert accepted.status_code == 200
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class is None

    def test_class_from_a_past_year_is_rejected(self, client, inventory):
        past = SchoolYear.objects.create(
            school=inventory["school"], label="2025/26", access_starts=date(2025, 8, 1), access_ends=date(2026, 8, 1),
            booking_opens=timezone.now() - timedelta(days=600), price_cents=2000,
        )
        past_class = ClassGroup.objects.create(school_year=past, label="6A", classroom=inventory["room"])

        assert put_child(client, inventory["pupil"], past_class.pk).status_code == 422
        inventory["pupil"].refresh_from_db()
        assert inventory["pupil"].current_class == inventory["group"]

    def test_class_of_another_school_is_rejected(self, client, inventory, settings):
        settings.GUARDIAN_SCHOOL_SLUG = inventory["school"].slug
        other = School.objects.create(name="Other school", slug="other-school")
        year = SchoolYear.objects.create(
            school=other, label="2027/28", access_starts=date(2027, 8, 1), access_ends=date(2028, 8, 1),
            booking_opens=timezone.now(), price_cents=2000,
        )
        room = Classroom.objects.create(floor=Floor.objects.create(school=other, label="Ground", level=0), label="1")
        foreign_class = ClassGroup.objects.create(school_year=year, label="7A", classroom=room)

        assert put_child(client, inventory["pupil"], foreign_class.pk).status_code == 422

    def test_unknown_class_id_is_not_found(self, client, inventory):
        assert put_child(client, inventory["pupil"], uuid4()).status_code == 404

    def test_changing_the_class_keeps_the_class_of_an_active_hold(self, client, inventory):
        created = hold(client, inventory).json()
        other_class = ClassGroup.objects.create(school_year=inventory["year"], label="7B", classroom=inventory["room"])

        assert put_child(client, inventory["pupil"], other_class.pk).status_code == 200
        assert client.get("/api/v1/holds").json()["items"][0]["class_label"] == "7A"
        assert hold(client, inventory).json()["id"] == created["id"]


def test_inventory_uuid_and_staff_gate(client, inventory, guardian):
    response = client.get(f"/api/v1/inventory/{inventory['school'].pk}")
    assert response.status_code == 200
    data = response.json()
    assert UUID(data["lockers"][0]["id"]) == inventory["locker"].pk
    assert "lock_ref" not in data["lockers"][0]
    assert "code_system" not in data["lockers"][0]
    assert data["classes"][0]["classroom"] == str(inventory["room"].pk)
    assert post(client, "/api/v1/schools", {"name": "Another", "slug": "another"}).status_code == 403
    guardian.is_staff = True
    guardian.save()
    assert post(client, "/api/v1/schools", {"name": "Another", "slug": "another"}).status_code == 200
    assert post(client, "/api/v1/schools", {"name": "Another", "slug": "another"}).status_code == 409


def test_staff_inventory_creation_and_management(client, inventory, guardian):
    guardian.is_staff = True
    guardian.save()
    floor = post(client, "/api/v1/floors", {"school_id": str(inventory["school"].pk), "label": "Upper", "level": 1})
    assert floor.status_code == 200
    room = post(client, "/api/v1/classrooms", {"floor_id": floor.json()["id"], "label": "202"})
    assert room.status_code == 200
    group = post(client, "/api/v1/classes", {"school_year_id": str(inventory["year"].pk), "classroom_id": room.json()["id"], "label": "7B"})
    assert group.status_code == 200
    unit = post(client, "/api/v1/locker-units", {"floor_id": floor.json()["id"], "number": 1})
    assert unit.status_code == 200
    locker = post(client, "/api/v1/lockers", {"unit_id": unit.json()["id"], "compartment": 1})
    assert locker.status_code == 200
    response = client.patch(f"/api/v1/classes/{inventory['group'].pk}/classroom", data=json.dumps({"classroom_id": room.json()["id"]}), content_type="application/json")
    assert response.status_code == 200
    inventory["group"].refresh_from_db()
    assert str(inventory["group"].classroom_id) == room.json()["id"]
    response = client.patch(f"/api/v1/school-years/{inventory['year'].pk}/booking-window", data=json.dumps({"enabled": False}), content_type="application/json")
    assert response.status_code == 200
    assert hold(client, inventory).status_code == 409
    assert client.patch(f"/api/v1/lockers/{inventory['locker'].pk}/condition", data=json.dumps({"serviceable": False}), content_type="application/json").status_code == 200
    inventory["locker"].refresh_from_db()
    assert not inventory["locker"].serviceable


class TestLockerConditionWithHold:
    @pytest.fixture
    def staff_client(self, client, guardian):
        guardian.is_staff = True
        guardian.save()
        return client

    @staticmethod
    def hold_on(inventory, year=None, expires_in=timedelta(minutes=30), status=Hold.Status.ACTIVE):
        year = year or inventory["year"]
        slot = LockerSlot.objects.create(locker=inventory["locker"], school_year=year)
        return Hold.objects.create(
            slot=slot, pupil=inventory["pupil"], school_year=year, class_label="7A",
            expires_at=timezone.now() + expires_in, status=status,
        )

    @staticmethod
    def set_serviceable(client, inventory, serviceable):
        path = f"/api/v1/lockers/{inventory['locker'].pk}/condition"
        return client.patch(path, data=json.dumps({"serviceable": serviceable}), content_type="application/json")

    def test_held_locker_cannot_be_taken_out_of_service(self, staff_client, inventory):
        self.hold_on(inventory)
        response = self.set_serviceable(staff_client, inventory, False)
        assert response.status_code == 409
        assert "reserved by a guardian" in response.json()["detail"]
        inventory["locker"].refresh_from_db()
        assert inventory["locker"].serviceable

    def test_hold_in_another_school_year_also_blocks(self, staff_client, inventory):
        other_year = SchoolYear.objects.create(
            school=inventory["school"], label="2028/29", access_starts=date(2028, 8, 1), access_ends=date(2029, 8, 1),
            booking_opens=timezone.now(), price_cents=2000,
        )
        self.hold_on(inventory, year=other_year)
        assert self.set_serviceable(staff_client, inventory, False).status_code == 409

    def test_locker_past_its_hold_deadline_can_be_taken_out_of_service(self, staff_client, inventory):
        self.hold_on(inventory, expires_in=-timedelta(seconds=1))
        assert self.set_serviceable(staff_client, inventory, False).status_code == 200
        inventory["locker"].refresh_from_db()
        assert not inventory["locker"].serviceable

    def test_locker_past_its_hold_deadline_with_an_open_payment_stays_in_service(self, staff_client, inventory):
        hold = self.hold_on(inventory, expires_in=-timedelta(seconds=1))
        PaymentAttempt.objects.create(hold=hold, provider="sumup", amount_cents=2000, currency="EUR", status="pending")
        assert self.set_serviceable(staff_client, inventory, False).status_code == 409
        inventory["locker"].refresh_from_db()
        assert inventory["locker"].serviceable

    @pytest.mark.parametrize("status", [Hold.Status.RELEASED, Hold.Status.EXPIRED, Hold.Status.CONSUMED])
    def test_locker_whose_hold_ended_can_be_taken_out_of_service(self, staff_client, inventory, status):
        self.hold_on(inventory, status=status)
        assert self.set_serviceable(staff_client, inventory, False).status_code == 200
        inventory["locker"].refresh_from_db()
        assert not inventory["locker"].serviceable

    def test_held_locker_can_always_be_put_back_in_service(self, staff_client, inventory):
        Locker.objects.filter(pk=inventory["locker"].pk).update(serviceable=False)
        self.hold_on(inventory)
        assert self.set_serviceable(staff_client, inventory, True).status_code == 200
        inventory["locker"].refresh_from_db()
        assert inventory["locker"].serviceable

    def test_guardian_cannot_change_the_condition(self, client, inventory):
        assert self.set_serviceable(client, inventory, False).status_code == 403
        inventory["locker"].refresh_from_db()
        assert inventory["locker"].serviceable

class TestLockerCodeSystemAssignment:
    def test_duplicate_nonempty_lock_refs_are_rejected(self, client, inventory, guardian):
        guardian.is_staff = True
        guardian.save()
        first = post(client, "/api/v1/lockers", {
            "unit_id": str(inventory["unit"].pk), "compartment": 2, "lock_ref": "eurolock-123",
        })
        duplicate = post(client, "/api/v1/lockers", {
            "unit_id": str(inventory["unit"].pk), "compartment": 3, "lock_ref": "eurolock-123",
        })

        assert first.status_code == 200
        assert duplicate.status_code == 409

    def test_multiple_lockers_may_have_no_code_system_or_lock_ref(self, client, inventory, guardian):
        guardian.is_staff = True
        guardian.save()
        first = post(client, "/api/v1/lockers", {
            "unit_id": str(inventory["unit"].pk), "compartment": 2,
        })
        second = post(client, "/api/v1/lockers", {
            "unit_id": str(inventory["unit"].pk), "compartment": 3,
        })

        assert first.status_code == 200
        assert second.status_code == 200


def test_staff_year_validation(client, inventory, guardian):
    guardian.is_staff = True
    guardian.save()
    now = timezone.now()
    payload = {
        "school_id": str(inventory["school"].pk), "label": "2028/29",
        "access_starts": "2028-08-01", "access_ends": "2029-08-01",
        "booking_opens": now.isoformat(),
        "price_cents": 2200,
    }
    assert post(client, "/api/v1/school-years", payload).status_code == 200
    assert post(client, "/api/v1/school-years", {**payload, "label": "overlap"}).status_code == 409
    assert post(client, "/api/v1/school-years", {**payload, "access_ends": "2028-07-01"}).status_code == 422
    assert post(client, "/api/v1/school-years", {**payload, "booking_opens": "2028-01-01T10:00:00"}).status_code == 422


def test_only_one_released_year_per_school(client, inventory, guardian):
    guardian.is_staff = True
    guardian.save()
    next_year = SchoolYear.objects.create(
        school=inventory["school"], label="2028/29", access_starts=date(2028, 8, 1), access_ends=date(2029, 8, 1),
        booking_opens=timezone.now(), price_cents=2000,
    )

    def window(year, enabled):
        path = f"/api/v1/school-years/{year.pk}/booking-window"
        return client.patch(path, data=json.dumps({"enabled": enabled}), content_type="application/json")

    assert window(next_year, True).status_code == 409
    assert window(inventory["year"], False).status_code == 200
    assert window(next_year, True).status_code == 200
    with pytest.raises(IntegrityError), transaction.atomic():
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=True)


def test_hold_shape_duration_retry_and_release(client, inventory):
    response = hold(client, inventory)
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"id", "locker_id", "pupil_id", "school_year_id", "class_label", "expires_at", "status"}
    stored = Hold.objects.get(pk=data["id"])
    assert abs((stored.expires_at - stored.created_at).total_seconds() - 900) < 1
    assert hold(client, inventory).json() == data
    assert client.get("/api/v1/holds").json()["items"][0] == data
    released = post(client, f"/api/v1/holds/{stored.pk}/release", {})
    assert released.status_code == 200
    assert released.json()["status"] == "released"
    assert post(client, f"/api/v1/holds/{stored.pk}/release", {}).json()["status"] == "released"
    assert hold(client, inventory).json()["id"] != data["id"]


def test_expired_hold_reclaimed(client, inventory):
    data = hold(client, inventory).json()
    Hold.objects.filter(pk=data["id"]).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert client.get("/api/v1/holds").json()["items"][0]["status"] == "expired"
    replacement = hold(client, inventory)
    assert replacement.status_code == 200
    assert replacement.json()["id"] != data["id"]
    assert Hold.objects.get(pk=data["id"]).status == "expired"


def test_ownership_closed_window_and_serviceability(client, inventory, other_guardian):
    other = Client()
    other.force_login(other_guardian)
    assert hold(other, inventory).status_code == 404
    created = hold(client, inventory).json()
    assert post(other, f"/api/v1/holds/{created['id']}/release", {}).status_code == 404
    post(client, f"/api/v1/holds/{created['id']}/release", {})
    year = inventory["year"]
    year.booking_enabled = False
    year.save()
    assert hold(client, inventory).status_code == 409
    year.booking_enabled = True
    year.booking_opens = timezone.now() + timedelta(days=1)
    year.save()
    assert hold(client, inventory).status_code == 409
    year.booking_opens = timezone.now() - timedelta(days=1)
    year.save()
    Locker.objects.filter(pk=inventory["locker"].pk).update(serviceable=False)
    assert hold(client, inventory).status_code == 409


def test_cross_school_validation(client, inventory):
    school = School.objects.create(name="Other school", slug="other")
    pupil = Pupil.objects.create(guardian=inventory["pupil"].guardian, school=school, first_name="Other", last_name="Child")
    assert put_child(client, pupil, inventory["group"].pk).status_code == 422
    assert post(client, "/api/v1/holds", {"pupil_id": str(uuid4()), "locker_id": str(inventory["locker"].pk)}).status_code == 404


def test_database_claim_constraints(client, inventory):
    created = hold(client, inventory).json()
    active = Hold.objects.get(pk=created["id"])
    claim = {"school_year": inventory["year"], "class_label": "7A", "expires_at": active.expires_at}
    with pytest.raises(IntegrityError), transaction.atomic():
        Hold.objects.create(slot=active.slot, pupil=active.pupil, **claim)
    other_locker = Locker.objects.create(unit=inventory["unit"], compartment=2)
    other_slot = LockerSlot.objects.create(locker=other_locker, school_year=inventory["year"])
    with pytest.raises(IntegrityError) as duplicate_pupil, transaction.atomic():
        Hold.objects.create(slot=other_slot, pupil=active.pupil, **claim)
    assert duplicate_pupil.value.__cause__.diag.constraint_name == "one_active_hold_per_pupil_and_year"
    other_pupil = Pupil.objects.create(guardian=inventory["pupil"].guardian, school=inventory["school"], first_name="Another", last_name="Child")
    with pytest.raises(IntegrityError) as duplicate_locker, transaction.atomic():
        Hold.objects.create(slot=active.slot, pupil=other_pupil, **claim)
    assert duplicate_locker.value.__cause__.diag.constraint_name == "one_active_hold_per_slot"
    with pytest.raises(IntegrityError), transaction.atomic():
        LockerSlot.objects.create(locker=inventory["locker"], school_year=inventory["year"])
    with pytest.raises(IntegrityError), transaction.atomic():
        Locker.objects.create(unit=inventory["unit"], compartment=1)


def test_one_confirmed_booking_per_pupil_and_year(inventory):
    first, second = (
        Hold.objects.create(
            slot=LockerSlot.objects.create(locker=Locker.objects.create(unit=inventory["unit"], compartment=number), school_year=inventory["year"]),
            pupil=inventory["pupil"], school_year=inventory["year"], class_label="7A",
            expires_at=timezone.now(), status=Hold.Status.CONSUMED,
        )
        for number in (2, 3)
    )
    booking = {"pupil": inventory["pupil"], "school_year": inventory["year"], "class_label": "7A",
               "amount_cents": 2000, "currency": "EUR", "status": Booking.Status.CONFIRMED}
    Booking.objects.create(slot=first.slot, hold=first, **booking)
    with pytest.raises(IntegrityError) as duplicate, transaction.atomic():
        Booking.objects.create(slot=second.slot, hold=second, **booking)
    assert duplicate.value.__cause__.diag.constraint_name == "one_confirmed_booking_per_pupil_and_year"


class TestHoldForCurrentClass:
    def test_hold_records_the_class_of_the_pupil(self, client, inventory):
        response = hold(client, inventory)

        assert response.status_code == 200
        assert (response.json()["pupil_id"], response.json()["class_label"]) == (str(inventory["pupil"].pk), "7A")

    def test_pupil_with_unknown_class_cannot_hold(self, client, inventory, guardian):
        pupil = Pupil.objects.create(guardian=guardian, school=inventory["school"], first_name="Unknown", last_name="Class")

        assert hold(client, inventory, pupil).status_code == 409
        assert not Hold.objects.exists()

    def test_pupil_with_class_of_another_year_cannot_hold(self, client, inventory, guardian):
        running = SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now() - timedelta(days=300), price_cents=2000,
        )
        last_years_class = ClassGroup.objects.create(school_year=running, label="6A", classroom=inventory["room"])
        pupil = Pupil.objects.create(
            guardian=guardian, school=inventory["school"], first_name="Last", last_name="Year", current_class=last_years_class,
        )

        assert hold(client, inventory, pupil).status_code == 409
        assert not Hold.objects.exists()

    def test_retry_after_the_class_moves_to_another_year_returns_the_existing_hold(self, client, inventory):
        created = hold(client, inventory).json()
        earlier = SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now() - timedelta(days=300), price_cents=2000,
        )
        earlier_class = ClassGroup.objects.create(school_year=earlier, label="6A", classroom=inventory["room"])
        Pupil.objects.filter(pk=inventory["pupil"].pk).update(current_class=earlier_class)

        retry = hold(client, inventory)

        assert retry.status_code == 200
        assert (retry.json()["id"], retry.json()["class_label"]) == (created["id"], "7A")

    def test_changing_the_class_keeps_the_class_of_the_hold(self, client, inventory):
        created = hold(client, inventory).json()
        other_class = ClassGroup.objects.create(school_year=inventory["year"], label="7B", classroom=inventory["room"])
        Pupil.objects.filter(pk=inventory["pupil"].pk).update(current_class=other_class)

        assert client.get("/api/v1/holds").json()["items"][0]["class_label"] == "7A"
        assert hold(client, inventory).json()["id"] == created["id"]


def test_no_payment_confirmation_endpoint(client, inventory):
    assert client.get("/api/v1/bookings").json() == {"items": [], "count": 0}
    assert post(client, "/api/v1/bookings", {"paid": True}).status_code == 405
    assert not Booking.objects.exists()


def test_csrf_enforced(guardian, inventory):
    client = Client(enforce_csrf_checks=True)
    client.force_login(guardian)
    assert hold(client, inventory).status_code == 403
    assert client.get("/_allauth/browser/v1/config").status_code == 200
    assert "csrftoken" in client.cookies
    response = client.post(
        "/api/v1/holds",
        data=json.dumps({"pupil_id": str(inventory["pupil"].pk), "locker_id": str(inventory["locker"].pk)}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
    )
    assert response.status_code == 200


class TestPromotionOnRelease:
    @pytest.fixture
    def staff_client(self, client, guardian, inventory):
        guardian.is_staff = True
        guardian.save()
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)
        return client

    @pytest.fixture
    def previous_year(self, inventory):
        return SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now() - timedelta(days=400), price_cents=2000,
        )

    @staticmethod
    def release(client, year, enabled=True):
        path = f"/api/v1/school-years/{year.pk}/booking-window"
        return client.patch(path, data=json.dumps({"enabled": enabled}), content_type="application/json")

    @staticmethod
    def pupil_in(inventory, group, first_name="Moving"):
        return Pupil.objects.create(
            guardian=inventory["pupil"].guardian, school=group.school_year.school if group else inventory["school"],
            first_name=first_name, last_name="Pupil", current_class=group,
        )

    def test_pupil_of_the_preceding_year_moves_to_the_next_grade(self, staff_client, inventory, previous_year):
        pupil = self.pupil_in(inventory, ClassGroup.objects.create(school_year=previous_year, label="6A", classroom=inventory["room"]))

        response = self.release(staff_client, inventory["year"])

        assert response.status_code == 200
        pupil.refresh_from_db()
        assert pupil.current_class == inventory["group"]

    def test_pupil_leaving_the_last_tracked_grade_moves_into_the_untracked_grade(self, staff_client, inventory, previous_year):
        eleventh = ClassGroup.objects.create(school_year=inventory["year"], label="11", classroom=inventory["room"])
        pupil = self.pupil_in(inventory, ClassGroup.objects.create(school_year=previous_year, label="10A", classroom=inventory["room"]))

        response = self.release(staff_client, inventory["year"])

        assert (response.status_code, response.json()["unresolved_pupils"]) == (200, [])
        pupil.refresh_from_db()
        assert pupil.current_class == eleventh

    def test_pupils_without_a_matching_class_keep_their_class_and_are_listed(self, staff_client, inventory, previous_year):
        final = ClassGroup.objects.create(school_year=previous_year, label="12", classroom=inventory["room"])
        unconfigured = ClassGroup.objects.create(school_year=previous_year, label="6B", classroom=inventory["room"])
        unreadable = ClassGroup.objects.create(school_year=previous_year, label="Q1", classroom=inventory["room"])
        ClassGroup.objects.create(school_year=inventory["year"], label="13", classroom=inventory["room"])
        classes = [final, unconfigured, unreadable]
        stuck = [self.pupil_in(inventory, group, name) for group, name in zip(classes, ["Final", "Unconfigured", "Unreadable"])]

        response = self.release(staff_client, inventory["year"])

        assert response.status_code == 200
        assert sorted(response.json()["unresolved_pupils"], key=lambda item: item["class_label"]) == [
            {"id": str(stuck[0].pk), "first_name": "Final", "last_name": "Pupil", "class_label": "12"},
            {"id": str(stuck[1].pk), "first_name": "Unconfigured", "last_name": "Pupil", "class_label": "6B"},
            {"id": str(stuck[2].pk), "first_name": "Unreadable", "last_name": "Pupil", "class_label": "Q1"},
        ]
        assert [Pupil.objects.get(pk=pupil.pk).current_class for pupil in stuck] == classes

    def test_pupils_outside_the_preceding_year_are_untouched(self, staff_client, inventory, previous_year):
        older = SchoolYear.objects.create(
            school=inventory["school"], label="2025/26", access_starts=date(2025, 8, 1), access_ends=date(2026, 8, 1),
            booking_opens=timezone.now() - timedelta(days=800), price_cents=2000,
        )
        ClassGroup.objects.create(school_year=inventory["year"], label="6A", classroom=inventory["room"])
        other_school = School.objects.create(name="Other school", slug="other-school")
        other_previous = SchoolYear.objects.create(
            school=other_school, label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now() - timedelta(days=400), price_cents=2000,
        )
        other_room = Classroom.objects.create(floor=Floor.objects.create(school=other_school, label="Ground", level=0), label="1")
        untouched = [
            inventory["pupil"],
            self.pupil_in(inventory, None, "Unknown"),
            self.pupil_in(inventory, ClassGroup.objects.create(school_year=older, label="5A", classroom=inventory["room"]), "Older"),
            self.pupil_in(inventory, ClassGroup.objects.create(school_year=other_previous, label="6A", classroom=other_room), "Other"),
        ]
        classes = [pupil.current_class for pupil in untouched]

        response = self.release(staff_client, inventory["year"])

        assert response.status_code == 200
        assert response.json()["unresolved_pupils"] == []
        assert [Pupil.objects.get(pk=pupil.pk).current_class for pupil in untouched] == classes

    def test_releasing_again_promotes_only_pupils_still_in_the_preceding_year(self, staff_client, inventory, previous_year):
        sixth = ClassGroup.objects.create(school_year=previous_year, label="6A", classroom=inventory["room"])
        ClassGroup.objects.create(school_year=inventory["year"], label="8A", classroom=inventory["room"])
        early = self.pupil_in(inventory, sixth, "Early")
        assert self.release(staff_client, inventory["year"]).status_code == 200
        late = self.pupil_in(inventory, sixth, "Late")

        response = self.release(staff_client, inventory["year"])

        assert response.status_code == 200
        assert [Pupil.objects.get(pk=pupil.pk).current_class for pupil in (early, late)] == [inventory["group"]] * 2

    def test_withdrawing_the_release_changes_no_class(self, staff_client, inventory, previous_year):
        sixth = ClassGroup.objects.create(school_year=previous_year, label="6A", classroom=inventory["room"])
        pupil = self.pupil_in(inventory, sixth)

        response = self.release(staff_client, inventory["year"], enabled=False)

        assert response.status_code == 200
        assert response.json() == {"id": str(inventory["year"].pk), "unresolved_pupils": []}
        assert Pupil.objects.get(pk=pupil.pk).current_class == sixth

    def test_promotion_keeps_the_class_recorded_on_earlier_holds(self, staff_client, inventory, previous_year):
        pupil = self.pupil_in(inventory, ClassGroup.objects.create(school_year=previous_year, label="6A", classroom=inventory["room"]))
        earlier = Hold.objects.create(
            slot=LockerSlot.objects.create(locker=inventory["locker"], school_year=previous_year), pupil=pupil,
            school_year=previous_year, class_label="6A", expires_at=timezone.now(), status=Hold.Status.CONSUMED,
        )

        assert self.release(staff_client, inventory["year"]).status_code == 200

        assert Hold.objects.get(pk=earlier.pk).class_label == "6A"


class TestAddClass:
    @pytest.fixture
    def staff_client(self, client, guardian):
        guardian.is_staff = True
        guardian.save()
        return client

    @staticmethod
    def add(client, inventory, label):
        return post(client, "/api/v1/classes", {
            "school_year_id": str(inventory["year"].pk), "classroom_id": str(inventory["room"].pk), "label": label,
        })

    def test_label_of_the_school_counting_system_is_accepted(self, staff_client, inventory):
        response = self.add(staff_client, inventory, "11")

        assert response.status_code == 200
        assert ClassGroup.objects.get(pk=response.json()["id"]).label == "11"

    @pytest.mark.parametrize("label", ["Q1", "7 A", "11A"])
    def test_label_outside_the_school_counting_system_is_rejected(self, staff_client, inventory, label):
        response = self.add(staff_client, inventory, label)

        assert response.status_code == 422
        assert not ClassGroup.objects.filter(label=label).exists()

    @pytest.mark.parametrize("label", ["7c", "07C", " 7C "])
    def test_label_is_stored_in_the_canonical_form(self, staff_client, inventory, label):
        response = self.add(staff_client, inventory, label)

        assert response.status_code == 200
        assert ClassGroup.objects.get(pk=response.json()["id"]).label == "7C"

    def test_label_meaning_an_existing_class_of_the_year_is_rejected(self, staff_client, inventory):
        response = self.add(staff_client, inventory, "07a")

        assert response.status_code == 409
        assert list(ClassGroup.objects.filter(school_year=inventory["year"]).values_list("label", flat=True)) == ["7A"]


class TestAddSchoolYear:
    def test_a_new_year_is_never_released(self, client, inventory, guardian):
        guardian.is_staff = True
        guardian.save()
        SchoolYear.objects.filter(pk=inventory["year"].pk).update(booking_enabled=False)

        response = post(client, "/api/v1/school-years", {
            "school_id": str(inventory["school"].pk), "label": "2029/30", "access_starts": "2029-08-01",
            "access_ends": "2030-08-01", "booking_opens": timezone.now().isoformat(), "booking_enabled": True, "price_cents": 2000,
        })

        assert response.status_code == 200
        assert not SchoolYear.objects.get(pk=response.json()["id"]).booking_enabled
