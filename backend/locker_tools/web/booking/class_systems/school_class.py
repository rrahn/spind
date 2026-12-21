from abc import ABC, abstractmethod
from typing import Self


class SchoolClass(ABC):
    """A class in a school's counting system, such as ``7A``."""

    @classmethod
    @abstractmethod
    def from_label(cls, label: str) -> Self:
        """Return the class represented by ``label``, or raise ``ValueError`` if it cannot be read."""

    @abstractmethod
    def label(self) -> str:
        """Return the class as written in the school, e.g. ``7A``."""

    @abstractmethod
    def next_grade(self) -> Self | None:
        """Return the class one grade up, or ``None`` after the final grade."""
