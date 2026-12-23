"""Read model for the guardian locker picker: floors, rooms and every compartment's availability for one pupil."""

from typing import Any
from uuid import UUID

from django.db.models import Q
from django.shortcuts import get_object_or_404
from ninja.errors import HttpError

from locker_tools.domain.locker_proximity import LockerCandidate, LockerProximity, MapPoint

from .models import Booking, Classroom, Floor, Hold, Locker, LockerUnit, Pupil, User
from .models.payment_attempt import hold_has_open_attempt, open_attempts
from .overview import released_year
from .services import database_now

FREE = "free"
TAKEN = "taken"
OUT_OF_SERVICE = "out_of_service"
HELD_BY_PUPIL = "held_by_pupil"


def locker_map(user: User, pupil_id: UUID) -> dict[str, Any]:
    """Availability for the released school year, without revealing who holds or booked a locker.

    The snapshot only guides the choice; the hold service decides who gets a locker.
    """
    pupil = get_object_or_404(Pupil.objects.select_related("current_class__classroom"), pk=pupil_id, guardian=user)
    now = database_now()
    year = released_year(pupil.school, now)
    if year is None:
        raise HttpError(409, "Booking is closed for this school year.")
    current_class = pupil.current_class
    if current_class is None or current_class.school_year_id != year.pk:
        raise HttpError(409, f"Choose the pupil's class for {year.label} before booking a locker.")
    if Booking.objects.filter(pupil=pupil, school_year=year, status=Booking.Status.CONFIRMED).exists():
        raise HttpError(409, "This pupil already has a booking for this school year.")

    booked = set(
        Booking.objects.filter(school_year=year, status=Booking.Status.CONFIRMED).values_list("slot__locker_id", flat=True)
    )
    holds = Hold.objects.filter(
        Q(expires_at__gt=now) | hold_has_open_attempt(), school_year=year, status=Hold.Status.ACTIVE,
    ).select_related("slot")
    held = {hold.slot.locker_id: hold for hold in holds}
    own_hold = next((hold for hold in held.values() if hold.pupil_id == pupil.pk), None)

    def status(locker: Locker) -> str:
        if own_hold is not None and own_hold.slot.locker_id == locker.pk:
            return HELD_BY_PUPIL
        if not locker.serviceable:
            return OUT_OF_SERVICE
        if locker.pk in booked or locker.pk in held:
            return TAKEN
        return FREE

    lockers_by_unit: dict[UUID, list[dict[str, Any]]] = {}
    for locker in Locker.objects.filter(unit__floor__school_id=pupil.school_id).order_by("compartment"):
        lockers_by_unit.setdefault(locker.unit_id, []).append(
            {"id": locker.pk, "compartment": locker.compartment, "status": status(locker)}
        )
    # Take units from the compartment snapshot so a compartment added meanwhile cannot surface a unit without one.
    units = list(
        LockerUnit.objects.filter(pk__in=lockers_by_unit.keys()).select_related("floor").order_by("floor__level", "number")
    )
    candidates = [
        LockerCandidate(
            unit_id=unit.pk, unit_number=unit.number, point=MapPoint(unit.floor.level, unit.x, unit.y),
            free_locker_id=next((c["id"] for c in lockers_by_unit[unit.pk] if c["status"] == FREE), None),
        )
        for unit in units
    ]

    def room_entry(room: Classroom) -> dict[str, Any]:
        point = MapPoint(room.floor.level, room.map_x, room.map_y)
        proximity = LockerProximity(point)
        suggestion = proximity.nearest_available(candidates)
        return {
            "id": room.pk, "label": room.label, "floor_id": room.floor_id, "x": room.map_x, "y": room.map_y,
            "suggestion": None if suggestion is None else {
                "unit_id": suggestion.unit_id, "locker_id": suggestion.locker_id,
                "crossed_floor": suggestion.crossed_floor,
            },
            "nearby_unit_ids": [c.unit_id for c in proximity.rank(c for c in candidates if c.point.level == point.level)],
        }

    return {
        "school_year": {"id": year.pk, "label": year.label, "price_cents": year.price_cents, "currency": year.currency},
        "pupil": {"id": pupil.pk, "first_name": pupil.first_name, "class_label": current_class.label},
        "classroom_id": current_class.classroom_id,
        "floors": [
            {"id": floor.pk, "label": floor.label, "level": floor.level, "plan": floor.image_path}
            for floor in Floor.objects.filter(school_id=pupil.school_id).order_by("level")
        ],
        "rooms": [
            room_entry(room)
            for room in Classroom.objects.filter(floor__school_id=pupil.school_id).select_related("floor").order_by("label")
        ],
        "units": [
            {
                "id": unit.pk, "floor_id": unit.floor_id, "number": unit.number, "x": unit.x, "y": unit.y,
                "compartments": lockers_by_unit[unit.pk],
            }
            for unit in units
        ],
        "hold": None if own_hold is None else {
            "id": own_hold.pk, "locker_id": own_hold.slot.locker_id, "expires_at": own_hold.expires_at,
            "payment_pending": open_attempts().filter(hold=own_hold).exists(),
        },
    }
