import logging
from uuid import UUID

from locker_tools.web.apps import code_systems

from .code_system import CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from .models import Locker, LockerCodeChangeStatus

logger = logging.getLogger(__name__)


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
    try:
        code_systems().get(locker.code_system).new_code(locker.lock_ref)
    except LockUnknown:
        record(locker_id, f"{locker.code_system} does not know lock {locker.lock_ref}")
    except CodeSystemUnavailable:
        record(locker_id, f"{locker.code_system} could not be reached; the code is unchanged")
    except OutcomeUnknown:
        record(locker_id, f"{locker.code_system} did not confirm the new code")
    except Exception as error:  # noqa: BLE001 - any failure must end in error, never a stuck pending code
        record(locker_id, f"Unexpected {type(error).__name__} from {locker.code_system}")
    else:
        LockerCodeChangeStatus.objects.filter(locker_id=locker_id, status=LockerCodeChangeStatus.Status.PENDING).update(
            status=LockerCodeChangeStatus.Status.READY,
        )


def record(locker_id: UUID, message: str) -> None:
    logger.error("No fresh code for locker %s: %s", locker_id, message)
    LockerCodeChangeStatus.objects.filter(locker_id=locker_id, status=LockerCodeChangeStatus.Status.PENDING).update(
        status=LockerCodeChangeStatus.Status.ERROR, error_message=message,
    )
