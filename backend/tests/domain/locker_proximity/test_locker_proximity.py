import uuid

from locker_tools.domain.locker_proximity import LockerCandidate, LockerProximity, MapPoint, Suggestion


class TestLockerProximity:
    room = MapPoint(level=1, x=1000, y=1000)

    @staticmethod
    def unit(number: int, level: int, x: int, y: int, *, free: bool = True) -> LockerCandidate:
        return LockerCandidate(uuid.uuid4(), number, MapPoint(level, x, y), uuid.uuid4() if free else None)

    @staticmethod
    def suggestion_for(candidate: LockerCandidate, *, crossed_floor: bool) -> Suggestion:
        assert candidate.free_locker_id is not None
        return Suggestion(candidate.unit_id, candidate.free_locker_id, crossed_floor)

    def test_ranks_all_units_closest_first_including_full_ones(self) -> None:
        near_full = self.unit(3, 1, 1100, 1000, free=False)
        middle = self.unit(2, 1, 3000, 1000)
        far = self.unit(1, 1, 8000, 1000)

        assert LockerProximity(self.room).rank([far, middle, near_full]) == [near_full, middle, far]

    def test_breaks_distance_ties_by_unit_number(self) -> None:
        left = self.unit(7, 1, 500, 1000)
        right = self.unit(4, 1, 1500, 1000)

        assert LockerProximity(self.room).rank([left, right]) == [right, left]

    def test_suggests_the_closest_unit_with_a_free_compartment_on_the_classroom_floor(self) -> None:
        full = self.unit(1, 1, 1100, 1000, free=False)
        open_ = self.unit(2, 1, 4000, 1000)
        upstairs = self.unit(3, 2, 1000, 1000)

        suggestion = LockerProximity(self.room).nearest_available([full, open_, upstairs])

        assert suggestion == self.suggestion_for(open_, crossed_floor=False)

    def test_moves_to_the_nearest_floor_when_the_classroom_floor_is_full(self) -> None:
        full = self.unit(1, 1, 1100, 1000, free=False)
        two_up = self.unit(2, 3, 1000, 1000)
        one_down = self.unit(3, 0, 9000, 9000)

        suggestion = LockerProximity(self.room).nearest_available([full, two_up, one_down])

        assert suggestion == self.suggestion_for(one_down, crossed_floor=True)

    def test_suggests_nothing_when_no_compartment_is_free(self) -> None:
        proximity = LockerProximity(self.room)

        assert proximity.nearest_available([]) is None
        assert proximity.nearest_available([self.unit(1, 1, 1000, 1000, free=False)]) is None
