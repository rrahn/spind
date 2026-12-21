from __future__ import annotations

import re
from typing import ClassVar, Self, cast

from .grade import Grade
from .school_class import SchoolClass
from .track import Track


class GradeTrackClass(SchoolClass):
    """Grades with a track letter up to grade 10 (``7A``), plain grades 11 and 12 (``11``)."""

    GRADE_RANGE: ClassVar[range] = range(5, 13)
    TRACKED_GRADES: ClassVar[frozenset[int]] = frozenset(range(5, 11))
    TRACKS: ClassVar[frozenset[Track]] = frozenset(Track(chr(code)) for code in range(ord("A"), ord("Z") + 1))
    LABEL: ClassVar[re.Pattern[str]] = re.compile(r"([0-9]+)([A-Za-z]?)")

    def __init__(self, grade: Grade, track: Track | None = None) -> None:
        self._check_grade(grade)
        self._check_track(grade, track)
        self._grade = grade
        self._track = track

    @classmethod
    def configured(
        cls,
        grades: range,
        tracked_grades: range,
        tracks: frozenset[Track],
    ) -> type[GradeTrackClass]:
        if not isinstance(grades, range) or not isinstance(tracked_grades, range):
            raise TypeError("Grade ranges must be range values.")
        if grades.start < 1 or grades.step != 1 or not grades:
            raise ValueError("The grade range must be non-empty and contiguous.")
        if tracked_grades.step != 1 or any(grade not in grades for grade in tracked_grades):
            raise ValueError("Tracked grades must be a contiguous subset of the grade range.")
        if not isinstance(tracks, frozenset):
            raise TypeError("Tracks must be a frozenset of Track values.")
        if not tracks or not all(isinstance(track, Track) for track in tracks):
            raise ValueError("At least one valid track must be configured.")
        configured_class = type(
            f"Configured{cls.__name__}",
            (cls,),
            {
                "__module__": cls.__module__,
                "GRADE_RANGE": grades,
                "TRACKED_GRADES": frozenset(tracked_grades),
                "TRACKS": tracks,
            },
        )
        return cast(type[GradeTrackClass], configured_class)

    @classmethod
    def from_label(cls, label: str) -> Self:
        if not isinstance(label, str):
            raise TypeError("A class label must be a string.")
        match = cls.LABEL.fullmatch(label)
        if match is None:
            raise ValueError(f"{label!r} is not a grade followed by a track letter.")
        grade = Grade(int(match[1]))
        track = Track(match[2]) if match[2] else None
        return cls(grade, track)

    @classmethod
    def _check_grade(cls, grade: Grade) -> None:
        if not isinstance(grade, Grade):
            raise TypeError("A grade must be a Grade value.")
        if grade.number not in cls.GRADE_RANGE:
            raise ValueError(
                f"Grade {grade.number} is outside {cls.GRADE_RANGE.start}-{cls.GRADE_RANGE.stop - 1}."
            )

    @property
    def grade(self) -> Grade:
        return self._grade

    @grade.setter
    def grade(self, value: Grade) -> None:
        self._check_grade(value)
        track = self._track if value.number in self.TRACKED_GRADES else None
        self._check_track(value, track)
        self._grade, self._track = value, track

    @property
    def track(self) -> Track | None:
        return self._track

    @track.setter
    def track(self, value: Track | None) -> None:
        self._check_track(self._grade, value)
        self._track = value

    def label(self) -> str:
        suffix = self._track.label if self._track is not None else ""
        return f"{self._grade.number}{suffix}"

    def next_grade(self) -> Self | None:
        next_number = self._grade.number + 1
        if next_number not in self.GRADE_RANGE:
            return None
        grade = Grade(next_number)
        track = self._track if next_number in self.TRACKED_GRADES else None
        return type(self)(grade, track)

    @classmethod
    def _check_track(cls, grade: Grade, track: Track | None) -> None:
        if track is not None and not isinstance(track, Track):
            raise TypeError("A track must be a Track value or None.")
        needs_track = grade.number in cls.TRACKED_GRADES
        if needs_track and track is None:
            raise ValueError(f"Grade {grade.number} needs a track.")
        if not needs_track and track is not None:
            raise ValueError(f"Grade {grade.number} has no track.")
        if track is not None and track not in cls.TRACKS:
            raise ValueError(f"Track {track.label!r} is not configured.")
