from datetime import date
from importlib import import_module

import pytest
from django.apps import apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from locker_tools.web.booking.models import ClassGroup, Placement, Pupil, SchoolYear

pytestmark = pytest.mark.django_db

current_class_migration = import_module("locker_tools.web.booking.migrations.0005_pupil_current_class")


class TestCurrentClassBackfill:
    def test_pupil_gets_the_class_of_its_latest_placement(self, inventory):
        earlier = SchoolYear.objects.create(
            school=inventory["school"], label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
            booking_opens=timezone.now(), price_cents=2000,
        )
        earlier_class = ClassGroup.objects.create(school_year=earlier, label="6A", classroom=inventory["room"])
        pupil = Pupil.objects.create(
            guardian=inventory["pupil"].guardian, school=inventory["school"], first_name="Placed", last_name="Twice",
        )
        Placement.objects.create(pupil=pupil, class_group=inventory["group"], school_year=inventory["year"])
        Placement.objects.create(pupil=pupil, class_group=earlier_class, school_year=earlier)

        current_class_migration.backfill_current_class(apps, None)

        pupil.refresh_from_db()
        assert pupil.current_class_id == inventory["group"].pk

    def test_pupil_without_placement_keeps_unknown_class(self, inventory):
        pupil = Pupil.objects.create(
            guardian=inventory["pupil"].guardian, school=inventory["school"], first_name="Never", last_name="Placed",
        )

        current_class_migration.backfill_current_class(apps, None)

        pupil.refresh_from_db()
        assert pupil.current_class_id is None


@pytest.mark.django_db(transaction=True)
class TestClaimClassBackfill:
    before = [("booking", "0005_pupil_current_class")]
    after = [("booking", "0007_claims_drop_placement")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_holds_and_bookings_keep_the_pupil_year_and_class_of_their_placement(self):
        old = self.migrate(self.before)
        try:
            model = old.get_model
            school = model("booking", "School").objects.create(name="Migrated school", slug="migrated")
            year = model("booking", "SchoolYear").objects.create(
                school=school, label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
                booking_opens=timezone.now(), price_cents=2000,
            )
            floor = model("booking", "Floor").objects.create(school=school, label="Ground", level=0)
            room = model("booking", "Classroom").objects.create(floor=floor, label="101")
            group = model("booking", "ClassGroup").objects.create(school_year=year, label="6B", classroom=room)
            unit = model("booking", "LockerUnit").objects.create(floor=floor, number=1)
            locker = model("booking", "Locker").objects.create(unit=unit, compartment=1)
            slot = model("booking", "LockerSlot").objects.create(locker=locker, school_year=year)
            guardian = model("booking", "User").objects.create(username="migrated", email="migrated@example.invalid")
            pupil = model("booking", "Pupil").objects.create(guardian=guardian, school=school, first_name="Old", last_name="Claim")
            placement = model("booking", "Placement").objects.create(pupil=pupil, class_group=group, school_year=year)
            hold = model("booking", "Hold").objects.create(slot=slot, placement=placement, expires_at=timezone.now(), status="consumed")
            booking = model("booking", "Booking").objects.create(
                slot=slot, placement=placement, hold=hold, amount_cents=2000, currency="EUR", status="confirmed",
            )

            new = self.migrate(self.after)

            for name, pk in [("Hold", hold.pk), ("Booking", booking.pk)]:
                claim = new.get_model("booking", name).objects.get(pk=pk)
                assert (claim.pupil_id, claim.school_year_id, claim.class_label) == (pupil.pk, year.pk, "6B")
        finally:
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
