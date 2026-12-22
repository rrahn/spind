import math
from dataclasses import dataclass

from .locker_candidate import LockerCandidate
from .map_point import MapPoint


@dataclass(frozen=True, order=True)
class ProximityCost:
    """How far a locker unit is from a classroom, compared field by field.

    Fewer floors away always wins, so a far unit on the same floor beats any unit on another
    floor without tuning a floor penalty. The unit number breaks remaining ties.
    """

    # Plans are wider than tall, so a vertical step on the plan counts less than a horizontal one.
    VERTICAL_WEIGHT = 0.6

    floors_away: int
    plan_distance: float
    unit_number: int

    @classmethod
    def between(cls, room: MapPoint, candidate: LockerCandidate) -> "ProximityCost":
        unit = candidate.point
        distance = (
            math.hypot(room.x - unit.x, (room.y - unit.y) * cls.VERTICAL_WEIGHT)
            if room.placed and unit.placed
            else math.inf
        )
        return cls(abs(room.level - unit.level), distance, candidate.unit_number)
