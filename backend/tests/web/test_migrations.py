from datetime import date
from importlib import import_module

import pytest
from django.apps import apps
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
