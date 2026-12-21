from abc import ABC, abstractmethod


class SchoolClass(ABC):
    """A class in a school's counting system, such as ``7A``."""

    @classmethod
    @abstractmethod
    def parse(cls, label):
        """Return the class written as ``label``; raise ``ValueError`` if the counting system cannot read it."""

    @property
    @abstractmethod
    def grade(self):
        """The year of schooling, e.g. ``7`` in ``7A``."""

    @grade.setter
    @abstractmethod
    def grade(self, value):
        """Move the class to another grade (repeat or skip); raise ``ValueError`` and keep the class if invalid."""

    @property
    @abstractmethod
    def track(self):
        """The track within a grade, e.g. ``A`` in ``7A``; empty if the grade has none."""

    @track.setter
    @abstractmethod
    def track(self, value):
        """Switch the track; raise ``ValueError`` and keep the class if invalid."""

    @abstractmethod
    def label(self):
        """Return the class as written in the school, e.g. ``7A``."""

    @abstractmethod
    def next_grade(self):
        """Return the class one grade up, or ``None`` after the final grade."""
