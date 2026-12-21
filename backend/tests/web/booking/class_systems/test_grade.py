import pytest

from locker_tools.web.booking.class_systems.grade import Grade


class TestGrade:
    @pytest.mark.parametrize("number", [1, 7, 12])
    def test_grade_holds_a_positive_integer(self, number: int) -> None:
        assert Grade(number).number == number

    @pytest.mark.parametrize("number", [0, -1])
    def test_non_positive_grade_values_are_rejected(self, number: int) -> None:
        with pytest.raises(ValueError):
            Grade(number)

    @pytest.mark.parametrize("number", [True, "7"])
    def test_non_integer_grade_values_are_rejected(self, number: object) -> None:
        with pytest.raises(TypeError):
            Grade(number)  # type: ignore[arg-type]
