import pytest

from locker_tools.web.booking.class_systems.grade import Grade
from locker_tools.web.booking.class_systems.grade_track import GradeTrackClass
from locker_tools.web.booking.class_systems.track import Track


class TestGradeTrackClass:
    @pytest.mark.parametrize(("label", "promoted"), [("7A", "8A"), ("9N", "10N"), ("10A", "11"), ("11", "12")])
    def test_next_grade_moves_up_one_grade(self, label: str, promoted: str) -> None:
        school_class = GradeTrackClass.from_label(label).next_grade()
        assert school_class is not None
        assert school_class.label() == promoted

    @pytest.mark.parametrize(("label", "canonical"), [("7a", "7A"), ("07A", "7A"), ("011", "11")])
    def test_labels_are_canonicalized(self, label: str, canonical: str) -> None:
        assert GradeTrackClass.from_label(label).label() == canonical

    def test_final_grade_has_no_next_grade(self) -> None:
        assert GradeTrackClass.from_label("12").next_grade() is None

    @pytest.mark.parametrize("label", ["Q1", "7 A", "", "7A1", "4A", "13", "7", "11A"])
    def test_labels_outside_the_counting_system_are_rejected(self, label: str) -> None:
        with pytest.raises(ValueError):
            GradeTrackClass.from_label(label)

    def test_grade_can_be_changed_with_a_grade_value(self) -> None:
        school_class = GradeTrackClass.from_label("7A")

        school_class.grade = Grade(9)

        assert (school_class.grade, school_class.label()) == (Grade(9), "9A")

    def test_track_can_be_changed_with_a_track_value(self) -> None:
        school_class = GradeTrackClass.from_label("7A")

        school_class.track = Track("N")

        assert (school_class.track, school_class.label()) == (Track("N"), "7N")

    def test_grade_change_to_an_untracked_grade_drops_track(self) -> None:
        school_class = GradeTrackClass.from_label("10A")

        school_class.grade = Grade(11)

        assert (school_class.track, school_class.label()) == (None, "11")

    def test_grade_change_to_a_tracked_grade_requires_existing_track(self) -> None:
        school_class = GradeTrackClass.from_label("11")

        with pytest.raises(ValueError):
            school_class.grade = Grade(10)

        assert (school_class.grade, school_class.track, school_class.label()) == (Grade(11), None, "11")

    def test_configured_ranges_and_tracks_are_used(self) -> None:
        configured = GradeTrackClass.configured(
            grades=range(5, 11),
            tracked_grades=range(5, 9),
            tracks=frozenset({Track("A"), Track("N")}),
        )

        school_class = configured.from_label("8N")
        promoted = school_class.next_grade()

        assert promoted is not None
        final = promoted.next_grade()
        assert final is not None
        assert (promoted.label(), final.label(), final.next_grade(), promoted.track) == ("9", "10", None, None)
        with pytest.raises(ValueError):
            configured.from_label("11")

    def test_configured_track_labels_are_enforced(self) -> None:
        configured = GradeTrackClass.configured(
            grades=range(5, 11),
            tracked_grades=range(5, 9),
            tracks=frozenset({Track("A"), Track("N")}),
        )

        with pytest.raises(ValueError):
            configured.from_label("7B")

    def test_invalid_changes_are_rejected_without_changing_the_class(self) -> None:
        school_class = GradeTrackClass.from_label("7A")
        untracked = GradeTrackClass.from_label("11")

        with pytest.raises(ValueError):
            school_class.grade = Grade(13)
        with pytest.raises(ValueError):
            untracked.track = Track("N")

        assert (school_class.grade, school_class.track, school_class.label()) == (Grade(7), Track("A"), "7A")
        assert (untracked.grade, untracked.track, untracked.label()) == (Grade(11), None, "11")

    def test_raw_values_are_rejected_by_runtime_guards(self) -> None:
        school_class = GradeTrackClass.from_label("7A")

        with pytest.raises(TypeError):
            school_class.grade = 7  # type: ignore[assignment]
        with pytest.raises(TypeError):
            school_class.track = "N"  # type: ignore[assignment]
