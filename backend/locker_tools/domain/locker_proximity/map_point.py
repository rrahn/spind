from dataclasses import dataclass


@dataclass(frozen=True)
class MapPoint:
    """A position on a floor plan: the floor's level and normalized plan coordinates (0-10000).

    A coordinate of 0 means the item has not been placed on the plan yet.
    """

    level: int
    x: int
    y: int

    @property
    def placed(self) -> bool:
        return self.x > 0 and self.y > 0
