"""Reveal a lock's code to the guardian who booked it; the code is read on demand and never stored."""

import logging
from uuid import UUID

from django.shortcuts import get_object_or_404

from locker_tools.web.apps import code_systems

from .code_system import AccessCode
from .models import Booking, LockerCodeChangeStatus, User
from .overview import is_current
from .services import database_now

logger = logging.getLogger(__name__)


class AccessCodeNotReady(Exception):
    """The booking is not current or confirmed, or its lock has no fresh code yet."""


class AccessCodeUnavailable(Exception):
    """The code system could not return the code right now."""


def reveal_access_code(user: User, booking_id: UUID) -> AccessCode:
    """Return the code that opens the locker of the user's own current booking.

    Raises Http404 for someone else's booking, AccessCodeNotReady unless the code change is ready, and
    AccessCodeUnavailable for any code-system failure. Logs never contain the code or the failure's message.
    """
    booking = get_object_or_404(
        Booking.objects.select_related("slot__school_year", "slot__locker__code_change_status"),
        pk=booking_id, pupil__guardian=user,
    )
    locker = booking.slot.locker
    code_change = getattr(locker, "code_change_status", None)
    if (
        not is_current(booking, database_now().date())
        or code_change is None
        or code_change.status != LockerCodeChangeStatus.Status.READY
    ):
        raise AccessCodeNotReady
    try:
        return code_systems().get(locker.code_system).current_code(locker.lock_ref)
    except Exception as error:  # noqa: BLE001 - every failure looks the same to the guardian
        logger.error("Could not read the code of locker %s: %s", locker.pk, type(error).__name__)
        raise AccessCodeUnavailable from None
