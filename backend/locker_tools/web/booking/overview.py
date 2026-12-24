"""Read model for the guardian dashboard: own children, own bookings and the booking release."""

from datetime import date

from django.conf import settings

from .models import Booking, ClassGroup, Pupil, School, SchoolYear
from .services import database_now

ACTIVE = (Booking.Status.CONFIRMED,)


def guardian_school():
    if settings.GUARDIAN_SCHOOL_SLUG:
        return School.objects.filter(slug=settings.GUARDIAN_SCHOOL_SLUG).first()
    schools = list(School.objects.all()[:2])
    return schools[0] if len(schools) == 1 else None


def released_year(school, now):
    """The school year management has released for booking right now, if any."""
    if school is None:
        return None
    return (
        SchoolYear.objects.filter(
            school=school, booking_enabled=True, booking_opens__lte=now,
        ).order_by("access_starts").first()
    )


def selectable_school_years(school, now):
    """Return configured current/upcoming years available for guardian class selection."""
    if school is None:
        return []

    today = now.date()
    current = (
        SchoolYear.objects.filter(school=school, access_starts__lte=today, access_ends__gt=today)
        .order_by("-access_starts").first()
    )
    upcoming = (
        SchoolYear.objects.filter(school=school, access_starts__gt=today)
        .order_by("access_starts").first()
    )
    if upcoming and upcoming.booking_enabled and upcoming.booking_opens <= now:
        candidates = [upcoming]
    else:
        candidates = [year for year in (current, upcoming) if year is not None]

    configured_year_ids = set(
        ClassGroup.objects.filter(school_year__in=candidates)
        .values_list("school_year_id", flat=True).distinct()
    )
    return [year for year in candidates if year.pk in configured_year_ids]


def is_current(booking: Booking, today: date) -> bool:
    """Current until the booked school year's access ends; a new release never moves it."""
    return booking.status in ACTIVE and booking.slot.school_year.access_ends > today


def locker_label(locker):
    return f"{locker.unit.number:03d}-{locker.compartment:02d}"


def guardian_overview(user):
    now = database_now()
    today = now.date()
    school = guardian_school()
    year = released_year(school, now)
    pupils = list(
        Pupil.objects.filter(guardian=user).select_related("current_class__classroom")
        .order_by("first_name", "last_name", "id")
    )
    bookings = list(
        Booking.objects.filter(pupil__guardian=user)
        .select_related("pupil", "slot__school_year", "slot__locker__unit__floor", "slot__locker__code_change_status")
        .order_by("-slot__school_year__access_starts", "-created_at")
    )
    released_booked = {b.pupil_id for b in bookings if year and b.slot.school_year_id == year.pk and b.status in ACTIVE}

    def child(pupil):
        current_class = pupil.current_class
        return {
            "id": pupil.pk,
            "first_name": pupil.first_name,
            "last_name": pupil.last_name,
            "class_id": current_class.pk if current_class else None,
            "class_label": current_class.label if current_class else None,
            "classroom": current_class.classroom.label if current_class else None,
            "can_book": (
                year is not None and current_class is not None
                and current_class.school_year_id == year.pk and pupil.pk not in released_booked
            ),
        }

    def booking(item):
        locker = item.slot.locker
        code_change = getattr(locker, "code_change_status", None)
        pupil = item.pupil
        status = item.status
        current = is_current(item, today)
        if status == Booking.Status.CONFIRMED and not current:
            status = "ended"
        return {
            "id": item.pk,
            "pupil_id": pupil.pk,
            "child_name": f"{pupil.first_name} {pupil.last_name}",
            "locker": locker_label(locker),
            "location": locker.unit.floor.label,
            "class_label": item.class_label,
            "school_year": item.slot.school_year.label,
            "status": status,
            "booked_at": item.created_at,
            "code_status": code_change.status if current and code_change else None,
        }

    return {
        "guardian": {"first_name": user.first_name, "last_name": user.last_name, "email": user.email},
        "children": [child(pupil) for pupil in pupils],
        "current_bookings": [booking(item) for item in bookings if is_current(item, today)],
        "past_bookings": [booking(item) for item in bookings if not is_current(item, today)],
        "release": {
            "open": year is not None,
            "school_year": year.label if year else None,
        },
    }
