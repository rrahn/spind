import pytest

from locker_tools.web.booking.class_systems.grade_track import GradeTrackClass


class TestGradeTrackClass:
    @pytest.mark.parametrize(("label", "promoted"), [("7A", "8A"), ("9N", "10N"), ("10A", "11"), ("11", "12")])
    def test_next_grade_moves_up_one_grade(self, label, promoted):
        assert GradeTrackClass.parse(label).next_grade().label() == promoted

    @pytest.mark.parametrize(("label", "canonical"), [("7a", "7A"), ("07A", "7A"), ("011", "11")])
    def test_labels_written_differently_read_as_the_same_class(self, label, canonical):
        assert GradeTrackClass.parse(label).label() == canonical

    def test_final_grade_has_no_next_grade(self):
        assert GradeTrackClass.parse("12").next_grade() is None

    @pytest.mark.parametrize("label", ["Q1", "7 A", "", "7A1", "4A", "13", "7", "11A"])
    def test_labels_outside_the_counting_system_are_rejected(self, label):
        with pytest.raises(ValueError):
            GradeTrackClass.parse(label)

    @pytest.mark.parametrize(("label", "grade", "changed"), [("7A", 7, "7A"), ("7A", 9, "9A"), ("10A", 12, "12"), ("12", 11, "11")])
    def test_setting_the_grade_repeats_or_skips_grades(self, label, grade, changed):
        school_class = GradeTrackClass.parse(label)

        school_class.grade = grade

        assert (school_class.grade, school_class.label()) == (grade, changed)

    def test_setting_the_track_switches_the_track(self):
        school_class = GradeTrackClass.parse("7A")

        school_class.track = "N"

        assert (school_class.track, school_class.label()) == ("N", "7N")

    @pytest.mark.parametrize(("label", "field", "value"), [
        ("7A", "grade", 13), ("7A", "grade", 4), ("11", "grade", 10), ("11", "track", "A"), ("7A", "track", ""), ("7A", "track", "AB"),
    ])
    def test_invalid_changes_are_rejected_and_keep_the_class(self, label, field, value):
        school_class = GradeTrackClass.parse(label)

        with pytest.raises(ValueError):
            setattr(school_class, field, value)

        assert school_class.label() == label
