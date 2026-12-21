from collections.abc import Iterable

from .locker_candidate import LockerCandidate
from .map_point import MapPoint
from .proximity_cost import ProximityCost
from .suggestion import Suggestion


class LockerProximity:
    """Ranks locker units by their proximity to one classroom."""

    def __init__(self, room: MapPoint) -> None:
        self._room = room

    def rank(self, candidates: Iterable[LockerCandidate]) -> list[LockerCandidate]:
        """All candidates, closest first, whether or not they still have a free compartment."""
        return sorted(candidates, key=lambda candidate: ProximityCost.between(self._room, candidate))

    def nearest_available(self, candidates: Iterable[LockerCandidate]) -> Suggestion | None:
        """The closest unit with a free compartment: on the classroom's floor if possible, else the nearest floor."""
        nearest = next((c for c in self.rank(candidates) if c.free_locker_id is not None), None)
        if nearest is None or nearest.free_locker_id is None:
            return None
        return Suggestion(
            unit_id=nearest.unit_id,
            locker_id=nearest.free_locker_id,
            crossed_floor=nearest.point.level != self._room.level,
        )
