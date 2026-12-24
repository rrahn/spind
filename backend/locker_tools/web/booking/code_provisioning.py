import logging
from datetime import timedelta
from uuid import UUID

from django.db.models.functions import Now

from locker_tools.web.apps import code_systems

from .code_system import CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from .models import Locker, LockerCodeChangeStatus

logger = logging.getLogger(__name__)

# Far beyond any code system's timeout: a code change still pending after this never gets an answer.
STALLED_AFTER = timedelta(minutes=5)


def provision_code(locker_id: UUID) -> None:
    """Advance a pending lock to a fresh code once and record whether that worked; the code is not kept.

    Any failure leaves the locker's code change status in ``error`` for staff. The message is Spind's own text, never the error's,
    so no code or code-system detail reaches the database.
    """
    locker = Locker.objects.get(pk=locker_id)
    if not locker.code_system or not locker.lock_ref:
        record(locker_id, "Locker has no code system")
        return
    if locker.code_system not in code_systems():
        record(locker_id, f"Code system {locker.code_system} is not available")
        return
    failure = None
    try:
        code_systems().get(locker.code_system).new_code(locker.lock_ref)
    except LockUnknown:
        failure = f"{locker.code_system} does not know lock {locker.lock_ref}"
    except CodeSystemUnavailable:
        failure = f"{locker.code_system} could not be reached; the code is unchanged"
    except OutcomeUnknown:
        failure = f"{locker.code_system} did not confirm the new code"
    except Exception as error:  # noqa: BLE001 - any failure must end in error, never a stuck pending code
        failure = f"Unexpected {type(error).__name__} from {locker.code_system}"
    # Recorded outside the handlers, so a failing write does not chain the code system's error and its message.
    if failure is not None:
        record(locker_id, failure)
        return
    LockerCodeChangeStatus.objects.filter(locker_id=locker_id, status=LockerCodeChangeStatus.Status.PENDING).update(
        status=LockerCodeChangeStatus.Status.READY,
    )


def record(locker_id: UUID, message: str) -> None:
    logger.error("No fresh code for locker %s: %s", locker_id, message)
    LockerCodeChangeStatus.objects.filter(locker_id=locker_id, status=LockerCodeChangeStatus.Status.PENDING).update(
        status=LockerCodeChangeStatus.Status.ERROR, error_message=message,
    )


def mark_stalled_codes() -> int:
    """Turn code changes that stayed pending too long into errors for staff and return how many; asks no code system.

    A pending code change whose process died is otherwise stuck, since every advance first claims a code change that
    is not pending. An answer arriving after this writes nothing, because it only updates a pending code change.
    """
    stalled = LockerCodeChangeStatus.objects.filter(
        status=LockerCodeChangeStatus.Status.PENDING, started_at__lt=Now() - STALLED_AFTER,
    )
    count = stalled.update(
        status=LockerCodeChangeStatus.Status.ERROR,
        error_message="The code change stalled; it may or may not have reached the code system",
    )
    if count:
        logger.error("Marked %s stalled lock code changes as errors.", count)
    return count
