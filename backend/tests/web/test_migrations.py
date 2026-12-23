from datetime import date
from uuid import UUID

import pytest
from django.apps.registry import Apps
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder
from django.utils import timezone

pytestmark = pytest.mark.django_db

@pytest.mark.django_db(transaction=True)
class TestCurrentClassBackfill:
    before = [("booking", "0004_one_released_year_per_school")]
    after = [("booking", "0005_pupil_current_class")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_pupil_gets_the_class_of_its_latest_placement_and_unknown_stays_unknown(self):
        old = self.migrate(self.before)
        try:
            model = old.get_model
            school = model("booking", "School").objects.create(name="Migrated school", slug="migrated")
            earlier = model("booking", "SchoolYear").objects.create(
                school=school, label="2025/26", access_starts=date(2025, 8, 1), access_ends=date(2026, 8, 1),
                booking_opens=timezone.now(), price_cents=2000,
            )
            latest = model("booking", "SchoolYear").objects.create(
                school=school, label="2026/27", access_starts=date(2026, 8, 1), access_ends=date(2027, 8, 1),
                booking_opens=timezone.now(), price_cents=2000,
            )
            floor = model("booking", "Floor").objects.create(school=school, label="Ground", level=0)
            room = model("booking", "Classroom").objects.create(floor=floor, label="101")
            earlier_class = model("booking", "ClassGroup").objects.create(school_year=earlier, label="6A", classroom=room)
            latest_class = model("booking", "ClassGroup").objects.create(school_year=latest, label="7A", classroom=room)
            guardian = model("booking", "User").objects.create(username="migrated", email="migrated@example.invalid")
            pupil = model("booking", "Pupil").objects.create(
                guardian=guardian, school=school, first_name="Placed", last_name="Twice",
            )
            unknown = model("booking", "Pupil").objects.create(
                guardian=guardian, school=school, first_name="Never", last_name="Placed",
            )
            placement = model("booking", "Placement")
            placement.objects.create(pupil=pupil, class_group=latest_class, school_year=latest)
            placement.objects.create(pupil=pupil, class_group=earlier_class, school_year=earlier)

            new = self.migrate(self.after)
            pupil_after = new.get_model("booking", "Pupil").objects.get(pk=pupil.pk)
            unknown_after = new.get_model("booking", "Pupil").objects.get(pk=unknown.pk)
            assert pupil_after.current_class_id == latest_class.pk
            assert unknown_after.current_class_id is None
        finally:
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
class TestClaimClassBackfill:
    before = [("booking", "0005_pupil_current_class")]
    after = [("booking", "0009_remove_placement")]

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
            pupil = model("booking", "Pupil").objects.create(
                guardian=guardian, school=school, first_name="Old", last_name="Claim", current_class=group,
            )
            placement = model("booking", "Placement").objects.create(pupil=pupil, class_group=group, school_year=year)
            hold = model("booking", "Hold").objects.create(slot=slot, placement=placement, expires_at=timezone.now(), status="consumed")
            booking = model("booking", "Booking").objects.create(
                slot=slot, placement=placement, hold=hold, amount_cents=2000, currency="EUR", status="confirmed",
            )

            new = self.migrate(self.after)

            for name, pk in [("Hold", hold.pk), ("Booking", booking.pk)]:
                claim = new.get_model("booking", name).objects.get(pk=pk)
                assert (claim.pupil_id, claim.school_year_id, claim.class_label) == (pupil.pk, year.pk, "6B")
            assert new.get_model("booking", "Pupil").objects.get(pk=pupil.pk).current_class_id == group.pk
            assert "booking_placement" not in connection.introspection.table_names()
            with pytest.raises(LookupError):
                new.get_model("booking", "Placement")
        finally:
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
class TestBookingStatusMigration:
    before = [("booking", "0011_locker_unique_nonempty_vendor_lock_id")]
    after = [("booking", "0012_derive_ended_booking_status")]

    def migrate(self, targets: list[tuple[str, str]]) -> Apps:
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_ended_bookings_become_confirmed_and_pending_bookings_are_preserved(self) -> None:
        old = self.migrate(self.before)
        try:
            model = old.get_model
            school = model("booking", "School").objects.create(name="Migrated school", slug="booking-status")
            year = model("booking", "SchoolYear").objects.create(
                school=school, label="2025/26", access_starts=date(2025, 8, 1),
                access_ends=date(2026, 8, 1), booking_opens=timezone.now(), price_cents=2000,
            )
            floor = model("booking", "Floor").objects.create(school=school, label="Ground", level=0)
            unit = model("booking", "LockerUnit").objects.create(floor=floor, number=1)
            guardian = model("booking", "User").objects.create(
                username="booking-status", email="booking-status@example.invalid",
            )

            booking_ids = {}
            for compartment, status in enumerate(("ended", "pending"), start=1):
                locker = model("booking", "Locker").objects.create(unit=unit, compartment=compartment)
                slot = model("booking", "LockerSlot").objects.create(locker=locker, school_year=year)
                pupil = model("booking", "Pupil").objects.create(
                    guardian=guardian, school=school, first_name=f"Pupil {compartment}", last_name="Migrated",
                )
                claim = {
                    "slot": slot, "pupil": pupil, "school_year": year, "class_label": "7A",
                }
                hold = model("booking", "Hold").objects.create(
                    **claim, expires_at=timezone.now(), status="consumed",
                )
                booking = model("booking", "Booking").objects.create(
                    **claim, hold=hold, status=status, amount_cents=2000, currency="EUR",
                )
                booking_ids[status] = booking.pk

            new = self.migrate(self.after)
            migrated = new.get_model("booking", "Booking")
            assert migrated.objects.get(pk=booking_ids["ended"]).status == "confirmed"
            assert migrated.objects.get(pk=booking_ids["pending"]).status == "pending"
            assert migrated._meta.get_field("status").choices == [
                ("pending", "Pending"), ("confirmed", "Confirmed"),
                ("cancelled", "Cancelled"), ("revoked", "Revoked"),
            ]
        finally:
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def conflicting_bookings(self, old: Apps, slug: str, claims: list[tuple[int, int, str]]) -> dict[UUID, str]:
        model = old.get_model
        school = model("booking", "School").objects.create(name="Conflicting school", slug=slug)
        year = model("booking", "SchoolYear").objects.create(
            school=school, label="2025/26", access_starts=date(2025, 8, 1),
            access_ends=date(2026, 8, 1), booking_opens=timezone.now(), price_cents=2000,
        )
        floor = model("booking", "Floor").objects.create(school=school, label="Ground", level=0)
        unit = model("booking", "LockerUnit").objects.create(floor=floor, number=1)
        guardian = model("booking", "User").objects.create(username=slug, email=f"{slug}@example.invalid")
        slots: dict[int, object] = {}
        pupils: dict[int, object] = {}
        bookings: dict[UUID, str] = {}
        for compartment, pupil_number, status in claims:
            if compartment not in slots:
                locker = model("booking", "Locker").objects.create(unit=unit, compartment=compartment)
                slots[compartment] = model("booking", "LockerSlot").objects.create(locker=locker, school_year=year)
            if pupil_number not in pupils:
                pupils[pupil_number] = model("booking", "Pupil").objects.create(
                    guardian=guardian, school=school, first_name=f"Pupil {pupil_number}", last_name="Conflict",
                )
            claim = {
                "slot": slots[compartment], "pupil": pupils[pupil_number], "school_year": year, "class_label": "7A",
            }
            hold = model("booking", "Hold").objects.create(**claim, expires_at=timezone.now(), status="consumed")
            booking = model("booking", "Booking").objects.create(
                **claim, hold=hold, status=status, amount_cents=2000, currency="EUR",
            )
            bookings[booking.pk] = status
        return bookings

    def assert_migration_stops(self, old: Apps, constraint: str, bookings: dict[UUID, str]) -> None:
        with pytest.raises(RuntimeError) as stopped:
            self.migrate(self.after)
        message = str(stopped.value)
        assert constraint in message
        assert "Staff must resolve these bookings manually" in message
        for booking_id in bookings:
            assert str(booking_id) in message
        booking = old.get_model("booking", "Booking")
        assert dict(booking.objects.filter(pk__in=bookings).values_list("pk", "status")) == bookings
        applied = MigrationRecorder(connection).applied_migrations()
        assert self.after[0] not in applied

    def remove_conflicts(self, old: Apps, bookings: dict[UUID, str]) -> None:
        booking = old.get_model("booking", "Booking")
        hold_ids = list(booking.objects.filter(pk__in=bookings).values_list("hold_id", flat=True))
        booking.objects.filter(pk__in=bookings).delete()
        old.get_model("booking", "Hold").objects.filter(pk__in=hold_ids).delete()

    def test_ended_and_confirmed_booking_on_the_same_slot_stop_the_migration(self) -> None:
        old = self.migrate(self.before)
        bookings: dict[UUID, str] = {}
        try:
            bookings = self.conflicting_bookings(old, "slot-conflict", [(1, 1, "ended"), (1, 2, "confirmed")])
            self.assert_migration_stops(old, "one_confirmed_booking_per_slot", bookings)
        finally:
            self.remove_conflicts(old, bookings)
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

    def test_two_ended_bookings_for_the_same_pupil_and_year_stop_the_migration(self) -> None:
        old = self.migrate(self.before)
        bookings: dict[UUID, str] = {}
        try:
            bookings = self.conflicting_bookings(old, "pupil-conflict", [(1, 1, "ended"), (2, 1, "ended")])
            self.assert_migration_stops(old, "one_confirmed_booking_per_pupil_and_year", bookings)
        finally:
            self.remove_conflicts(old, bookings)
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
class TestPendingBookingRemoval:
    before = [("booking", "0013_one_open_payment_attempt_per_hold")]
    after = [("booking", "0014_remove_pending_booking_status")]

    def migrate(self, targets: list[tuple[str, str]]) -> Apps:
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_unpaid_bookings_and_their_tickets_and_credentials_are_deleted_and_paid_ones_kept(self) -> None:
        old = self.migrate(self.before)
        try:
            model = old.get_model
            school = model("booking", "School").objects.create(name="Pending school", slug="pending-removal")
            year = model("booking", "SchoolYear").objects.create(
                school=school, label="2025/26", access_starts=date(2025, 8, 1),
                access_ends=date(2026, 8, 1), booking_opens=timezone.now(), price_cents=2000,
            )
            floor = model("booking", "Floor").objects.create(school=school, label="Ground", level=0)
            unit = model("booking", "LockerUnit").objects.create(floor=floor, number=1)
            guardian = model("booking", "User").objects.create(
                username="pending-removal", email="pending-removal@example.invalid",
            )
            booking_ids = {}
            for compartment, status in enumerate(("confirmed", "pending"), start=1):
                locker = model("booking", "Locker").objects.create(unit=unit, compartment=compartment)
                slot = model("booking", "LockerSlot").objects.create(locker=locker, school_year=year)
                pupil = model("booking", "Pupil").objects.create(
                    guardian=guardian, school=school, first_name=f"Pupil {compartment}", last_name="Migrated",
                )
                claim = {"slot": slot, "pupil": pupil, "school_year": year, "class_label": "7A"}
                hold = model("booking", "Hold").objects.create(**claim, expires_at=timezone.now(), status="consumed")
                booking = model("booking", "Booking").objects.create(
                    **claim, hold=hold, status=status, amount_cents=2000, currency="EUR",
                )
                model("booking", "SupportTicket").objects.create(booking=booking, opened_by=guardian, message="Fach klemmt")
                model("booking", "AccessCredential").objects.create(booking=booking)
                booking_ids[status] = booking.pk

            new = self.migrate(self.after)
            migrated = new.get_model("booking", "Booking")
            assert list(migrated.objects.filter(pupil__guardian_id=guardian.pk).values_list("pk", "status")) == [
                (booking_ids["confirmed"], "confirmed"),
            ]
            for dependent in ("SupportTicket", "AccessCredential"):
                assert list(new.get_model("booking", dependent).objects.filter(
                    booking__pupil__guardian_id=guardian.pk,
                ).values_list("booking_id", flat=True)) == [booking_ids["confirmed"]]
            assert migrated._meta.get_field("status").choices == [
                ("confirmed", "Confirmed"), ("cancelled", "Cancelled"), ("revoked", "Revoked"),
            ]
        finally:
            self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
