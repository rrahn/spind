"""Counting systems a school can number its classes with; ``School.class_system`` stores the ID."""

from .grade_track import GradeTrackClass
from .school_class import SchoolClass

CLASS_SYSTEMS = {"grade_track": GradeTrackClass}
CLASS_SYSTEM_CHOICES = [("grade_track", "Grade and track (5A-10N, then 11-12)")]
DEFAULT_CLASS_SYSTEM = "grade_track"


def class_system(school):
    """Return the ``SchoolClass`` implementation of the school's counting system."""
    return CLASS_SYSTEMS[school.class_system]


__all__ = ["CLASS_SYSTEMS", "CLASS_SYSTEM_CHOICES", "DEFAULT_CLASS_SYSTEM", "GradeTrackClass", "SchoolClass", "class_system"]
