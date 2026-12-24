import os
from datetime import date, timedelta
from uuid import UUID

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from locker_tools.web.apps import code_systems
from locker_tools.web.booking.models import (
    Booking,
    ClassGroup,
    Classroom,
    Floor,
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

# Synthetic family for the verified scenario guardian: local/test databases only.
GUARDIAN_EMAIL = "verified-parent@example.invalid"
SCHOOL_SLUG = "demo-schule"
NEIGHBOUR_EMAIL = "neighbour-family@example.invalid"


def label(start):
    return f"{start}/{(start + 1) % 100:02d}"


COMPARTMENTS_PER_UNIT = 12
# Mila's past, running and upcoming lockers -> the locks of the RAS test account.
RAS_TEST_LOCKS = ("394166", "394167", "394168")


class Command(BaseCommand):
    help = "Seed a demo school, released next school year and a synthetic family for the guardian dashboard."

    def add_arguments(self, parser):
        parser.add_argument(
            "--ras-test-locks", action="store_true",
            help="Assign Mila's three booked lockers to the RAS test locks 394166-394168 (needs RAS_API_KEY).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not os.environ.get("DJANGO_SETTINGS_MODULE", "").endswith("settings_test"):
            raise CommandError("Refusing to seed synthetic data outside debug or test settings.")
        # Startup refuses lockers assigned to an unregistered code system.
        if options["ras_test_locks"] and "RasCodeSystem" not in code_systems():
            raise CommandError("--ras-test-locks needs RAS_API_KEY, otherwise the server refuses to start.")
        call_command("seed_auth_scenarios", stdout=self.stdout)
        with transaction.atomic():
            self.seed(ras_test_locks=options["ras_test_locks"])

    def seed(self, ras_test_locks=False):
        now = timezone.now()
        today = timezone.localdate()
        current = today.year if today.month >= 8 else today.year - 1
        school, _ = School.objects.get_or_create(slug=SCHOOL_SLUG, defaults={"name": "Demo-Gesamtschule"})

        def year(start, enabled, opens):
            result, _ = SchoolYear.objects.update_or_create(school=school, label=label(start), defaults={
                "access_starts": date(start, 8, 1), "access_ends": date(start + 1, 8, 1),
                "booking_opens": opens, "booking_enabled": enabled, "price_cents": 2000,
            })
            return result

        past = year(current - 1, False, now - timedelta(days=500))
        this = year(current, False, now - timedelta(days=200))
        upcoming = year(current + 1, True, now - timedelta(days=1))

        def floor(level, name, plan):
            return Floor.objects.update_or_create(school=school, level=level, defaults={"label": name, "image_path": plan})[0]

        ground = floor(0, "Erdgeschoss", "/assets/plans/hwg-floor-plan-eg.png")
        first = floor(1, "1. Obergeschoss", "/assets/plans/hwg-floor-plan-1g.png")
        second = floor(2, "2. Obergeschoss", "/assets/plans/hwg-floor-plan-2g.png")
        third = floor(3, "3. Obergeschoss", "/assets/plans/hwg-floor-plan-3g.png")
        old_rooms = [
            (ground, {"104": "007", "108": "012", "110": "018"}),
            (first, {"203": "103", "204": "114", "207": "117"}),
            (second, {"305": "201", "308": "209"}),
        ]
        for floor_, labels in old_rooms:
            for old, new in labels.items():
                Classroom.objects.filter(floor=floor_, label=old).update(label=new)
        # Every floor starts from the EG placement: each room anchor is its door's midpoint on the wall's outer
        # face (the picker draws the room box away from the corridor), and 13 cabinets. Adjust each floor's
        # anchors separately.
        room_anchors = [(470, 3156), (1415, 3156), (1600, 9839), (2735, 7843), (4435, 7843), (5565, 7843), (7830, 7843)]
        floor_rooms = [
            (ground, ["007", "012", "003", "041", "045", "048", "052"]),
            (first, ["103", "114", "101", "141", "145", "148", "152"]),
            (second, ["201", "209", "203", "241", "245", "248", "252"]),
            (third, ["301", "309", "303", "341", "345", "348", "352"]),
        ]
        # Drop rooms from earlier drafts unless a class still uses them.
        for floor_, labels in floor_rooms:
            Classroom.objects.filter(floor=floor_, classgroup__isnull=True).exclude(label__in=labels).delete()
        room_positions = [
            (floor_, label, x, y)
            for floor_, labels in floor_rooms
            for label, (x, y) in zip(labels, room_anchors, strict=True)
        ]
        rooms = {
            label: Classroom.objects.update_or_create(
                floor=floor_, label=label, defaults={"map_x": x, "map_y": y},
            )[0]
            for floor_, label, x, y in room_positions
        }
        # Cabinet spots shared by the plans: eight along the top corridor (left to right), then the pair at
        # the stairs in the bottom-left corner. Numbers are floor * 100 + n (shown as 001, 101, ...), so a
        # floor can gain a cabinet without renumbering the others.
        corridor = [(2130, 3760), (2770, 3760), (3260, 3760), (3890, 3760),
                    (4970, 3760), (5610, 3760), (6100, 3760), (6730, 3760)]
        stairs = [(480, 7210), (835, 7210)]
        floor_units = [
            (ground, corridor + stairs),
            (first, corridor + stairs),
            (second, corridor[:6] + stairs),
            (third, stairs),
        ]
        unit_positions = [
            (floor_, floor_.level * 100 + index, x, y)
            for floor_, anchors in floor_units
            for index, (x, y) in enumerate(anchors, start=1)
        ]
        self.remove_stale_units(school, {(floor_.pk, number) for floor_, number, _, _ in unit_positions})
        # Every unit has the same 3 × 4 layout.
        lockers = {}
        for floor_, number, x, y in unit_positions:
            unit, _ = LockerUnit.objects.update_or_create(floor=floor_, number=number, defaults={"x": x, "y": y})
            for compartment in range(1, COMPARTMENTS_PER_UNIT + 1):
                lockers[(number, compartment)] = Locker.objects.get_or_create(unit=unit, compartment=compartment)[0]
        Locker.objects.filter(unit__floor__school=school).update(serviceable=True)
        for key in [(101, 8), (3, 4)]:
            Locker.objects.filter(pk=lockers[key].pk).update(serviceable=False)

        def group(school_year, name, room):
            return ClassGroup.objects.update_or_create(
                school_year=school_year, label=name, defaults={"classroom": rooms[room]},
            )[0]

        guardian = User.objects.get(email__iexact=GUARDIAN_EMAIL)

        def child(first_name, classes):
            pupil, _ = Pupil.objects.get_or_create(guardian=guardian, school=school, first_name=first_name, last_name="Beispiel")
            groups = {year_: group(year_, name, room) for year_, name, room in classes}
            pupil.current_class = groups[classes[-1][0]]
            pupil.save(update_fields=["current_class"])
            return pupil, groups

        mila, mila_classes = child("Mila", [(past, "6N", "103"), (this, "7N", "103"), (upcoming, "8N", "114")])
        child("Jonas", [(this, "5A", "007"), (upcoming, "6A", "007")])

        def book(school_year, locker, status):
            """Return the locker Mila holds in that year."""
            # Reconcile per pupil and year: after a rollover an existing booking may sit on another locker.
            existing = Booking.objects.filter(pupil=mila, school_year=school_year)
            if existing.update(status=status):
                return existing.get().slot.locker
            slot, _ = LockerSlot.objects.get_or_create(locker=locker, school_year=school_year)
            claim = {"slot": slot, "pupil": mila, "school_year": school_year, "class_label": mila_classes[school_year].label}
            hold = Hold.objects.create(**claim, expires_at=now, status=Hold.Status.CONSUMED)
            Booking.objects.create(**claim, hold=hold, status=status, amount_cents=2000, currency="EUR")
            return locker

        # Another synthetic family already booked some lockers, so the picker shows unavailable compartments.
        neighbour = User.objects.filter(email__iexact=NEIGHBOUR_EMAIL).first() or User.objects.create_user(
            username="seed-neighbour-family", email=NEIGHBOUR_EMAIL,
        )
        taken = [(1, 1), (1, 2), (1, 5), (101, 1), (101, 4), (101, 5), (101, 6), (101, 9), (102, 1), (102, 2), (201, 3)]
        taken.extend((10, compartment) for compartment in range(1, COMPARTMENTS_PER_UNIT + 1))
        for index, key in enumerate(taken):
            pupil, _ = Pupil.objects.get_or_create(
                guardian=neighbour, school=school, first_name=f"Nachbarkind {index + 1}", last_name="Beispiel",
            )
            group_ = group(upcoming, "8N", "114")
            pupil.current_class = group_
            pupil.save(update_fields=["current_class"])
            if Booking.objects.filter(pupil=pupil, school_year=upcoming).exists():
                continue
            slot, _ = LockerSlot.objects.get_or_create(locker=lockers[key], school_year=upcoming)
            # A demo guardian may have reserved or booked this compartment after an earlier seed run.
            if (
                Booking.objects.filter(slot=slot, status=Booking.Status.CONFIRMED).exists()
                or Hold.objects.filter(slot=slot, status=Hold.Status.ACTIVE, expires_at__gt=now).exists()
            ):
                continue
            claim = {"slot": slot, "pupil": pupil, "school_year": upcoming, "class_label": group_.label}
            hold = Hold.objects.create(**claim, expires_at=now, status=Hold.Status.CONSUMED)
            Booking.objects.create(**claim, hold=hold, status=Booking.Status.CONFIRMED, amount_cents=2000, currency="EUR")

        milas_lockers = [
            book(past, lockers[(1, 4)], Booking.Status.CONFIRMED),
            book(this, lockers[(101, 2)], Booking.Status.CONFIRMED),
            book(upcoming, lockers[(101, 3)], Booking.Status.CONFIRMED),
        ]
        if ras_test_locks:
            # A rerun after a booking moved would otherwise put a test lock on two lockers; the simulator takes the old one.
            Locker.objects.filter(lock_ref__in=RAS_TEST_LOCKS).update(code_system="", lock_ref="")
        if "SimulatorCodeSystem" in code_systems():
            simulator = code_systems().get("SimulatorCodeSystem")
            for locker in Locker.objects.filter(unit__floor__school=school, code_system=""):
                lock_ref = f"sim-{locker.pk}"
                simulator.provision_lock(lock_ref)
                Locker.objects.filter(pk=locker.pk).update(code_system="SimulatorCodeSystem", lock_ref=lock_ref)
        if ras_test_locks:
            for locker, lock_ref in zip(milas_lockers, RAS_TEST_LOCKS, strict=True):
                Locker.objects.filter(pk=locker.pk).update(code_system="RasCodeSystem", lock_ref=lock_ref)
            self.stdout.write(f"RAS test locks {', '.join(RAS_TEST_LOCKS)} assigned to Mila's lockers")
        # Seeded bookings skip payment, so no code change ran; their current codes are the ones to show.
        for locker in milas_lockers[1:]:
            if Locker.objects.filter(pk=locker.pk).exclude(code_system="").exists():
                LockerCodeChangeStatus.objects.get_or_create(
                    locker=locker, defaults={"status": LockerCodeChangeStatus.Status.READY, "started_at": now},
                )
        self.stdout.write(f"{school.name}: {past.label} in the history, {this.label} running, {upcoming.label} released")
        self.stdout.write(f"{GUARDIAN_EMAIL}: Mila booked for {this.label} and {upcoming.label}, Jonas can still book")

    @staticmethod
    def remove_stale_units(school: School, keep: set[tuple[UUID, int]]) -> None:
        """Delete units from earlier drafts with everything that references them (all relations are PROTECT)."""
        stale = [
            unit.pk for unit in LockerUnit.objects.filter(floor__school=school)
            if (unit.floor_id, unit.number) not in keep
        ]
        slots = LockerSlot.objects.filter(locker__unit_id__in=stale)
        bookings = Booking.objects.filter(slot__in=slots)
        SupportTicket.objects.filter(booking__in=bookings).delete()
        bookings.delete()
        holds = Hold.objects.filter(slot__in=slots)
        PaymentAttempt.objects.filter(hold__in=holds).delete()
        holds.delete()
        slots.delete()
        LockerCodeChangeStatus.objects.filter(locker__unit_id__in=stale).delete()
        Locker.objects.filter(unit_id__in=stale).delete()
        LockerUnit.objects.filter(pk__in=stale).delete()
