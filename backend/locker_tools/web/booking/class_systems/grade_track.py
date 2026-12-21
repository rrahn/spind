import re

from .school_class import SchoolClass


class GradeTrackClass(SchoolClass):
    """Grades with a track letter up to grade 10 (``7A``), plain grades 11 and 12 (``11``)."""

    FIRST_GRADE = 5
    LAST_GRADE = 12
    LAST_TRACKED_GRADE = 10
    LABEL = re.compile(r"(\d+)([A-Za-z]*)")

    def __init__(self, grade, track=""):
        track = track.upper()
        self._check(grade, track)
        self._grade = grade
        self._track = track

    @classmethod
    def parse(cls, label):
        match = cls.LABEL.fullmatch(label)
        if match is None:
            raise ValueError(f"{label!r} is not a grade followed by a track letter.")
        return cls(int(match[1]), match[2])

    @classmethod
    def _check(cls, grade, track):
        if not cls.FIRST_GRADE <= grade <= cls.LAST_GRADE:
            raise ValueError(f"Grade {grade} is outside {cls.FIRST_GRADE}-{cls.LAST_GRADE}.")
        if grade <= cls.LAST_TRACKED_GRADE and not track:
            raise ValueError(f"Grade {grade} needs a track.")
        if grade > cls.LAST_TRACKED_GRADE and track:
            raise ValueError(f"Grade {grade} has no track.")
        if track and not (len(track) == 1 and track.isalpha()):
            raise ValueError(f"Track {track!r} is not a single letter.")

    @property
    def grade(self):
        return self._grade

    @grade.setter
    def grade(self, value):
        track = self._track if value <= self.LAST_TRACKED_GRADE else ""
        self._check(value, track)
        self._grade, self._track = value, track

    @property
    def track(self):
        return self._track

    @track.setter
    def track(self, value):
        value = value.upper()
        self._check(self._grade, value)
        self._track = value

    def label(self):
        return f"{self._grade}{self._track}"

    def next_grade(self):
        if self._grade == self.LAST_GRADE:
            return None
        grade = self._grade + 1
        return type(self)(grade, self._track if grade <= self.LAST_TRACKED_GRADE else "")
