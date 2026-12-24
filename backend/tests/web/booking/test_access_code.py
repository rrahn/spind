import logging
from datetime import date, timedelta
from typing import Any

import pytest
from django.test import Client
from django.utils import timezone

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.code_system import AccessCode, CodeSystemUnavailable, LockUnknown
from locker_tools.web.booking.models import (
    Booking,
    Hold,
    Locker,
    LockerCodeChangeStatus,
    LockerSlot,
    SchoolYear,
    User,
)

pytestmark = pytest.mark.django_db


class UnreachableCodeSystem:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def current_code(self, lock_ref: str) -> AccessCode:
        raise self.error

    def new_code(self, lock_ref: str) -> AccessCode:
        raise self.error


class OnlyUnreachableCodeSystem:
    def __init__(self, error: Exception) -> None:
        self.code_system = UnreachableCodeSystem(error)

    def __contains__(self, key: str) -> bool:
        return key == "SimulatorCodeSystem"

    def get(self, key: str) -> UnreachableCodeSystem:
        return self.code_system


class TestRevealAccessCode:
    """The owner of a current, confirmed booking reads its lock's code on demand; nobody else, at no other time."""

    @staticmethod
    def booking(
        inventory: dict[str, Any], year: SchoolYear | None = None, status: str = Booking.Status.CONFIRMED,
        code_status: str | None = "ready",
    ) -> Booking:
        locker: Locker = inventory["locker"]
        Locker.objects.filter(pk=locker.pk).update(code_system="SimulatorCodeSystem", lock_ref="sim-reveal")
        code_systems().get("SimulatorCodeSystem").provision_lock("sim-reveal")  # type: ignore[attr-defined]
        if code_status is not None:
            LockerCodeChangeStatus.objects.create(locker=locker, status=code_status, started_at=timezone.now())
        year = year or inventory["year"]
        slot = LockerSlot.objects.create(locker=locker, school_year=year)
        claim = {"slot": slot, "pupil": inventory["pupil"], "school_year": year, "class_label": "7A"}
        hold = Hold.objects.create(**claim, expires_at=timezone.now(), status=Hold.Status.CONSUMED)
        return Booking.objects.create(**claim, hold=hold, status=status, amount_cents=2000, currency="EUR")

    @staticmethod
    def reveal(client: Client, booking: Booking) -> Any:
        return client.post(f"/api/v1/bookings/{booking.pk}/access-code/reveal")

    def test_owner_gets_the_current_code_and_nothing_caches_it(self, client: Client, inventory: dict[str, Any]) -> None:
        booking = self.booking(inventory)

        response = self.reveal(client, booking)

        assert response.status_code == 200
        assert response.json() == {"code": code_systems().get("SimulatorCodeSystem").current_code("sim-reveal")}
        assert response.json()["code"].isdigit()
        assert "no-store" in response["Cache-Control"]

    def test_another_guardian_cannot_tell_the_booking_exists(
        self, inventory: dict[str, Any], other_guardian: User,
    ) -> None:
        booking = self.booking(inventory)
        stranger = Client()
        stranger.force_login(other_guardian)

        assert self.reveal(stranger, booking).status_code == 404

    def test_signed_out_visitor_gets_nothing(self, inventory: dict[str, Any]) -> None:
        assert self.reveal(Client(), self.booking(inventory)).status_code == 401

    def test_a_request_without_csrf_token_is_refused(self, inventory: dict[str, Any], guardian: User) -> None:
        client = Client(enforce_csrf_checks=True)
        client.force_login(guardian)

        assert self.reveal(client, self.booking(inventory)).status_code == 403

    @pytest.mark.parametrize("code_status", ["pending", "error", None])
    def test_no_code_until_the_code_change_is_ready(
        self, client: Client, inventory: dict[str, Any], code_status: str | None,
    ) -> None:
        response = self.reveal(client, self.booking(inventory, code_status=code_status))

        assert response.status_code == 409
        assert "code" not in response.json()

    def test_no_code_for_a_booking_whose_access_ended(self, client: Client, inventory: dict[str, Any]) -> None:
        ended = SchoolYear.objects.create(
            school=inventory["school"], label="2025/26", access_starts=date(2025, 8, 1), access_ends=date(2026, 8, 1),
            booking_opens=timezone.now() - timedelta(days=500), price_cents=2000,
        )

        assert self.reveal(client, self.booking(inventory, year=ended)).status_code == 409

    def test_no_code_for_a_booking_that_is_not_confirmed(self, client: Client, inventory: dict[str, Any]) -> None:
        booking = self.booking(inventory, status=Booking.Status.CANCELLED)

        assert self.reveal(client, booking).status_code == 409

    @pytest.mark.parametrize("error", [CodeSystemUnavailable(), LockUnknown(), RuntimeError("1234")])
    def test_code_system_failure_is_unavailable_and_logs_no_detail(
        self, client: Client, inventory: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture, error: Exception,
    ) -> None:
        booking = self.booking(inventory)
        monkeypatch.setattr(
            "locker_tools.web.booking.access_code.code_systems", lambda: OnlyUnreachableCodeSystem(error),
        )
        caplog.set_level(logging.DEBUG)

        response = self.reveal(client, booking)

        assert response.status_code == 503
        assert "1234" not in caplog.text
        assert "1234" not in response.content.decode()
