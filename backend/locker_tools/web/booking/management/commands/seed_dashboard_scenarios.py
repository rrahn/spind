import os
from datetime import date, timedelta

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from locker_tools.web.booking.models import (
    Booking,
    ClassGroup,
    Classroom,
    Floor,
    Hold,
    Locker,
    LockerSlot,
    LockerUnit,
    Pupil,
    School,
    SchoolYear,
    User,
)

# Synthetic family for the verified scenario guardian: local/test databases only.
GUARDIAN_EMAIL = "verified-parent@example.invalid"
SCHOOL_SLUG = "demo-schule"


def label(start):
    return f"{start}/{(start + 1) % 100:02d}"


class Command(BaseCommand):
    help = "Seed a demo school, released next school year and a synthetic family for the guardian dashboard."

    def handle(self, *args, **options):
        if not settings.DEBUG and not os.environ.get("DJANGO_SETTINGS_MODULE", "").endswith("settings_test"):
            raise CommandError("Refusing to seed synthetic data outside debug or test settings.")
        call_command("seed_auth_scenarios", stdout=self.stdout)
        with transaction.atomic():
            self.seed()

    def seed(self):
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

        ground, _ = Floor.objects.get_or_create(school=school, level=0, defaults={"label": "Erdgeschoss · Gebäudeteil A"})
        first, _ = Floor.objects.get_or_create(school=school, level=1, defaults={"label": "1. Obergeschoss · Gebäudeteil B"})
        rooms = {name: Classroom.objects.get_or_create(floor=floor, label=name)[0]
                 for floor, name in [(ground, "108"), (first, "203"), (first, "204")]}
        lockers = {}
        for floor, number in [(ground, 1), (first, 2)]:
            unit, _ = LockerUnit.objects.get_or_create(floor=floor, number=number)
            for compartment in range(1, 5):
                lockers[(number, compartment)] = Locker.objects.get_or_create(unit=unit, compartment=compartment)[0]

        def group(school_year, name, room):
            return ClassGroup.objects.get_or_create(school_year=school_year, label=name, defaults={"classroom": rooms[room]})[0]

        guardian = User.objects.get(email__iexact=GUARDIAN_EMAIL)

        def child(first_name, classes):
            pupil, _ = Pupil.objects.get_or_create(guardian=guardian, school=school, first_name=first_name, last_name="Beispiel")
            groups = {year_: group(year_, name, room) for year_, name, room in classes}
            pupil.current_class = groups[classes[-1][0]]
            pupil.save(update_fields=["current_class"])
            return pupil, groups

        mila, mila_classes = child("Mila", [(past, "6N", "203"), (this, "7N", "203"), (upcoming, "8N", "204")])
        child("Jonas", [(this, "5A", "108"), (upcoming, "6A", "108")])

        def book(school_year, locker, status):
            # Reconcile per pupil and year: after a rollover an existing booking may sit on another locker.
            if Booking.objects.filter(pupil=mila, school_year=school_year).update(status=status):
                return
            slot, _ = LockerSlot.objects.get_or_create(locker=locker, school_year=school_year)
            claim = {"slot": slot, "pupil": mila, "school_year": school_year, "class_label": mila_classes[school_year].label}
            hold = Hold.objects.create(**claim, expires_at=now, status=Hold.Status.CONSUMED)
            Booking.objects.create(**claim, hold=hold, status=status, amount_cents=2000, currency="EUR")

        book(past, lockers[(1, 4)], Booking.Status.ENDED)
        book(this, lockers[(2, 2)], Booking.Status.CONFIRMED)
        book(upcoming, lockers[(2, 3)], Booking.Status.CONFIRMED)
        self.stdout.write(f"{school.name}: {past.label} and {this.label} in the history, {upcoming.label} released and current")
        self.stdout.write(f"{GUARDIAN_EMAIL}: Mila booked for {upcoming.label}, Jonas can still book")
