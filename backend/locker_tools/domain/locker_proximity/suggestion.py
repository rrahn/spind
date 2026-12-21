from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Suggestion:
    """The compartment to preselect for a classroom; ``crossed_floor`` is set when it lies on another floor."""

    unit_id: UUID
    locker_id: UUID
    crossed_floor: bool
