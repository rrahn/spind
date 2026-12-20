"""Read model for the guardian dashboard: own children, own bookings and the booking release."""

from django.conf import settings

from .models import Booking, ClassGroup, Placement, Pupil, School, SchoolYear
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


def active_year(school, released, today):
    """The one school year the dashboard treats as current.

    Releasing a year makes it current immediately, so earlier bookings move to the history.
    Without a release the running year (already started) is current.
    """
    if released is not None:
        return released
    if school is None:
        return None
    return SchoolYear.objects.filter(school=school, access_starts__lte=today).order_by("-access_starts").first()


def selectable_school_years(school, now):
    """Return configured current/upcoming years available for guardian class selection."""
    if school is None:
        return []

    today = now.date()
    current = (
        SchoolYear.objects.filter(school=school, access_starts__lte=today)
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


def locker_label(locker):
    return f"{locker.unit.number}-{locker.compartment:02d}"


def guardian_overview(user):
    now = database_now()
    today = now.date()
    school = guardian_school()
    year = released_year(school, now)
    current_year = active_year(school, year, today)
    pupils = list(Pupil.objects.filter(guardian=user).order_by("first_name", "last_name", "id"))
    placements = (
        Placement.objects.filter(pupil__in=pupils)
        .select_related("class_group__classroom", "school_year")
        .order_by("school_year__access_starts")
    )
    latest = {placement.pupil_id: placement for placement in placements}
    in_current = {placement.pupil_id: placement for placement in placements if current_year and placement.school_year_id == current_year.pk}
    bookings = list(
        Booking.objects.filter(placement__pupil__guardian=user).exclude(status=Booking.Status.PENDING)
        .select_related("placement__pupil", "placement__class_group__classroom", "slot__school_year", "slot__locker__unit__floor")
        .order_by("-slot__school_year__access_starts", "-created_at")
    )
    def is_current(booking):
        booked_year = booking.slot.school_year
        if booking.status not in ACTIVE or booked_year.access_ends <= today:
            return False
        return current_year is None or booked_year.pk == current_year.pk

    released_booked = {b.placement.pupil_id for b in bookings if year and b.slot.school_year_id == year.pk and b.status in ACTIVE}

    def child(pupil):
        placement = in_current.get(pupil.pk) or latest.get(pupil.pk)
        return {
            "id": pupil.pk,
            "first_name": pupil.first_name,
            "last_name": pupil.last_name,
            "class_label": placement.class_group.label if placement else None,
            "classroom": placement.class_group.classroom.label if placement else None,
            "can_book": year is not None and pupil.pk in in_current and pupil.pk not in released_booked,
        }

    def booking(item):
        locker = item.slot.locker
        pupil = item.placement.pupil
        return {
            "id": item.pk,
            "pupil_id": pupil.pk,
            "child_name": f"{pupil.first_name} {pupil.last_name}",
            "locker": locker_label(locker),
            "location": locker.unit.floor.label,
            "classroom": item.placement.class_group.classroom.label,
            "school_year": item.slot.school_year.label,
            "status": item.status,
            "booked_at": item.created_at,
        }

    return {
        "guardian": {"first_name": user.first_name, "last_name": user.last_name, "email": user.email},
        "children": [child(pupil) for pupil in pupils],
        "current_bookings": [booking(item) for item in bookings if is_current(item)],
        "past_bookings": [booking(item) for item in bookings if not is_current(item)],
        "release": {
            "open": year is not None,
            "school_year": year.label if year else None,
        },
    }
