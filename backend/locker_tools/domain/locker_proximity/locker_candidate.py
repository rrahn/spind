from dataclasses import dataclass
from uuid import UUID

from .map_point import MapPoint


@dataclass(frozen=True)
class LockerCandidate:
    """A locker unit with its plan position and its first free compartment, if any."""

    unit_id: UUID
    unit_number: int
    point: MapPoint
    free_locker_id: UUID | None
