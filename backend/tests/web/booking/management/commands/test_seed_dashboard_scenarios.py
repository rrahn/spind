import io
from collections.abc import Iterator
from typing import Any

import pytest
from django.apps import apps
from django.core.management import CommandError, call_command

from locker_tools.web.booking.models import Booking, Locker, LockerSlot
from locker_tools.web.code_simulator.models import SimulatedLock

pytestmark = pytest.mark.django_db


class TestSeedRasTestLocks:
    @pytest.fixture
    def ras_configured(self, settings: Any) -> Iterator[None]:
        config = apps.get_app_config("web")
        settings.RAS_API_KEY = "test-only-not-a-ras-key"
        config.ready()
        yield
        settings.RAS_API_KEY = ""
        config.ready()

    @staticmethod
    def ras_lockers() -> dict[str, set[str]]:
        lockers = Locker.objects.filter(code_system="RasCodeSystem")
        return {
            locker.lock_ref: set(Booking.objects.filter(slot__locker=locker).values_list("pupil__first_name", flat=True))
            for locker in lockers
        }

    def test_lockers_stay_unassigned_by_default(self) -> None:
        call_command("seed_dashboard_scenarios", stdout=io.StringIO())

        assert self.ras_lockers() == {}

    def test_refuses_to_assign_ras_locks_without_an_api_key(self) -> None:
        with pytest.raises(CommandError, match="RAS_API_KEY"):
            call_command("seed_dashboard_scenarios", "--ras-test-locks", stdout=io.StringIO())

        assert not Locker.objects.exists()

    @pytest.mark.usefixtures("ras_configured")
    def test_assigns_milas_booked_lockers_to_the_three_test_locks_repeatably(self) -> None:
        for _ in range(2):
            call_command("seed_dashboard_scenarios", "--ras-test-locks", stdout=io.StringIO())

        assert self.ras_lockers() == {"394166": {"Mila"}, "394167": {"Mila"}, "394168": {"Mila"}}
        call_command("check_code_systems")

    @pytest.mark.usefixtures("ras_configured")
    def test_follows_milas_booking_after_it_moved_to_another_locker(self) -> None:
        call_command("seed_dashboard_scenarios", "--ras-test-locks", stdout=io.StringIO())
        booking = Booking.objects.filter(pupil__first_name="Mila").latest("school_year__access_starts")
        free = Locker.objects.exclude(lockerslot__school_year=booking.school_year).first()
        assert free is not None
        booking.slot = LockerSlot.objects.create(locker=free, school_year=booking.school_year)
        booking.save(update_fields=["slot"])

        call_command("seed_dashboard_scenarios", "--ras-test-locks", stdout=io.StringIO())

        assert self.ras_lockers() == {"394166": {"Mila"}, "394167": {"Mila"}, "394168": {"Mila"}}
        assert not Locker.objects.filter(code_system="").exists()


class TestSeedSimulatedLocks:
    def test_maps_every_locker_to_a_simulated_lock_repeatably(self) -> None:
        for _ in range(2):
            call_command("seed_dashboard_scenarios", stdout=io.StringIO())

        refs = set(Locker.objects.values_list("lock_ref", flat=True))
        assert set(Locker.objects.values_list("code_system", flat=True)) == {"SimulatorCodeSystem"}
        assert set(SimulatedLock.objects.values_list("lock_ref", flat=True)) == refs
        assert set(SimulatedLock.objects.values_list("generation", flat=True)) == {0}
        call_command("check_code_systems")
