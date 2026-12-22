import math
import uuid

from locker_tools.domain.locker_proximity import LockerCandidate, MapPoint, ProximityCost


class TestProximityCost:
    room = MapPoint(level=1, x=1000, y=1000)

    @staticmethod
    def unit_at(level: int, x: int, y: int) -> LockerCandidate:
        return LockerCandidate(uuid.uuid4(), 1, MapPoint(level, x, y), uuid.uuid4())

    def test_weights_vertical_plan_distance_less_than_horizontal(self) -> None:
        sideways = ProximityCost.between(self.room, self.unit_at(1, 2000, 1000))
        below = ProximityCost.between(self.room, self.unit_at(1, 1000, 2000))

        assert below < sideways
        assert below.plan_distance == 600

    def test_any_unit_on_the_same_floor_beats_a_unit_on_another_floor(self) -> None:
        far_on_floor = ProximityCost.between(self.room, self.unit_at(1, 9000, 9000))
        right_above = ProximityCost.between(self.room, self.unit_at(2, 1000, 1000))

        assert far_on_floor < right_above

    def test_counts_floors_away_in_both_directions(self) -> None:
        assert ProximityCost.between(self.room, self.unit_at(0, 1, 1)).floors_away == 1
        assert ProximityCost.between(self.room, self.unit_at(3, 1, 1)).floors_away == 2

    def test_unplaced_units_or_rooms_sort_after_placed_ones(self) -> None:
        unplaced = ProximityCost.between(self.room, self.unit_at(1, 0, 0))
        unplaced_room = ProximityCost.between(MapPoint(1, 0, 0), self.unit_at(1, 1000, 1000))

        assert unplaced.plan_distance == math.inf
        assert unplaced_room.plan_distance == math.inf
        assert ProximityCost.between(self.room, self.unit_at(1, 9000, 9000)) < unplaced
