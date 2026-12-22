from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from allauth.account.models import EmailAddress
from django.db import connection, transaction
from django.db.models import Q
from django.http import HttpRequest
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from .class_systems import SchoolClass, class_system
from .models import Booking, ClassGroup, Hold, Locker, LockerSlot, Pupil, SchoolYear, User
from .models.payment_attempt import hold_has_open_attempt, open_attempts


def verified_guardian(request: HttpRequest) -> None:
    if not request.user.is_authenticated:
        raise HttpError(403, "Verify your email before accessing pupil or booking operations.")
    if not EmailAddress.objects.filter(user=request.user, email__iexact=request.user.email, verified=True).exists():
        raise HttpError(403, "Verify your email before accessing pupil or booking operations.")


def database_now() -> datetime:
    with connection.cursor() as cursor:
        cursor.execute("SELECT clock_timestamp()")
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("The database did not return its current time.")
        return cast(datetime, row[0])


def locker_is_held(locker: Locker, now: datetime) -> bool:
    """Whether a hold in any school year still locks `locker` at `now`: before its deadline or while its payment is open."""
    return Hold.objects.filter(
        Q(expires_at__gt=now) | hold_has_open_attempt(), slot__locker=locker, status=Hold.Status.ACTIVE,
    ).exists()


@transaction.atomic
def acquire_hold(user: User, pupil_id: UUID, locker_id: UUID) -> Hold:
    """Hold a locker in the released school year for a pupil whose current class belongs to that year."""
    pupil = get_object_or_404(Pupil, pk=pupil_id, guardian=user)
    # NO KEY UPDATE still serialises hold operations per year but lets concurrent foreign-key checks on the year pass.
    year = SchoolYear.objects.select_for_update(no_key=True).filter(school_id=pupil.school_id, booking_enabled=True).first()
    now = database_now()
    if year is None or year.booking_opens > now:
        raise HttpError(409, "Booking is closed for this school year.")
    pupil = Pupil.objects.select_for_update().get(pk=pupil.pk)
    locker = get_object_or_404(Locker.objects.select_for_update().select_related("unit__floor"), pk=locker_id)
    if locker.unit.floor.school_id != year.school_id:
        raise HttpError(422, "Pupil, locker and school year must belong to the same school.")
    if not locker.serviceable:
        raise HttpError(409, "This locker is out of service.")
    slot, _ = LockerSlot.objects.get_or_create(locker=locker, school_year=year)
    slot = LockerSlot.objects.select_for_update().get(pk=slot.pk)
    # Waiting for the record locks can cross a hold's deadline, so expiry uses the clock after locking.
    now = database_now()
    Hold.objects.filter(slot__school_year=year, status=Hold.Status.ACTIVE, expires_at__lte=now).exclude(
        hold_has_open_attempt(),
    ).update(status=Hold.Status.EXPIRED)
    if Booking.objects.filter(slot=slot, status=Booking.Status.CONFIRMED).exists():
        raise HttpError(409, "This locker is already booked. Choose another locker.")
    if Booking.objects.filter(pupil=pupil, school_year=year, status=Booking.Status.CONFIRMED).exists():
        raise HttpError(409, "This pupil already has a booking for this school year.")
    own_hold = Hold.objects.filter(pupil=pupil, school_year=year, status=Hold.Status.ACTIVE).first()
    if own_hold and own_hold.slot_id == slot.pk:
        return own_hold
    current_class = pupil.current_class
    if current_class is None or current_class.school_year_id != year.pk:
        raise HttpError(409, f"Choose the pupil's class for {year.label} before booking a locker.")
    if own_hold:
        raise HttpError(409, "Release the pupil's existing hold before choosing another locker.")
    if Hold.objects.filter(slot=slot, status=Hold.Status.ACTIVE).exists():
        raise HttpError(409, "This locker was selected by someone else. Choose another locker.")
    return Hold.objects.create(
        slot=slot, pupil=pupil, school_year=year, class_label=current_class.label, expires_at=now + timedelta(minutes=30),
    )


@transaction.atomic
def release_hold(user: User, hold_id: UUID) -> Hold:
    hold = get_object_or_404(Hold.objects.select_related("slot"), pk=hold_id, pupil__guardian=user)
    SchoolYear.objects.select_for_update().get(pk=hold.slot.school_year_id)
    hold = Hold.objects.select_for_update().get(pk=hold.pk)
    if hold.status == Hold.Status.CONSUMED:
        raise HttpError(409, "A consumed hold cannot be released.")
    if hold.status == Hold.Status.ACTIVE and open_attempts().filter(hold=hold).exists():
        raise HttpError(409, "Payment in progress. The hold cannot be released yet.")
    if hold.status == Hold.Status.ACTIVE:
        hold.status = Hold.Status.EXPIRED if hold.expires_at <= database_now() else Hold.Status.RELEASED
        hold.save(update_fields=["status"])
    return hold


def next_grade_label(system: type[SchoolClass], label: str) -> str | None:
    """Return the label one grade up in ``system``, or None for the final grade or an unreadable label."""
    try:
        promoted = system.from_label(label).next_grade()
    except ValueError:
        return None
    return promoted.label() if promoted else None


def promote_pupils(year: SchoolYear) -> list[Pupil]:
    """Move pupils of the school year preceding ``year`` into the matching class of the next grade in ``year``.

    Returns the pupils left in their old class: final grade, a label the school's counting system cannot read,
    or no matching class in ``year``.
    """
    preceding: SchoolYear | None = SchoolYear.objects.filter(
        school_id=year.school_id, access_starts__lt=year.access_starts
    ).order_by("-access_starts").first()
    if preceding is None:
        return []
    system = class_system(year.school)
    targets = {group.label: group for group in ClassGroup.objects.filter(school_year=year)}
    unresolved: list[Pupil] = []
    for pupil in Pupil.objects.select_for_update(of=("self",)).select_related("current_class").filter(current_class__school_year=preceding):
        current_class: ClassGroup | None = pupil.current_class
        if current_class is None:
            continue
        target_label = next_grade_label(system, current_class.label)
        target = targets.get(target_label) if target_label is not None else None
        if target is None:
            unresolved.append(pupil)
            continue
        pupil.current_class = target
        pupil.save(update_fields=["current_class"])
    return unresolved
