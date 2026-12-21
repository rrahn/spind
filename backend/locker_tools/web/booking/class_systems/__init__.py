"""Counting systems a school can number its classes with; ``School.class_system`` stores the ID."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .grade import Grade
from .grade_track import GradeTrackClass
from .school_class import SchoolClass
from .track import Track

CLASS_SYSTEMS = {"grade_track": GradeTrackClass}
CLASS_SYSTEM_CHOICES = [("grade_track", "Grade and track (5A-10N, then 11-12)")]
DEFAULT_CLASS_SYSTEM = "grade_track"


if TYPE_CHECKING:
    from ..models.school import School


def class_system(school: School) -> type[SchoolClass]:
    """Return the ``SchoolClass`` implementation of the school's counting system."""
    return CLASS_SYSTEMS[school.class_system]


__all__ = [
    "CLASS_SYSTEMS",
    "CLASS_SYSTEM_CHOICES",
    "DEFAULT_CLASS_SYSTEM",
    "Grade",
    "GradeTrackClass",
    "SchoolClass",
    "Track",
    "class_system",
]
