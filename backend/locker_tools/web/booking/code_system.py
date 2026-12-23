from typing import NewType, Protocol

AccessCode = NewType("AccessCode", str)


class LockUnknown(Exception):
    """The code system does not recognize this lock reference; retrying will not help."""


class CodeSystemUnavailable(Exception):
    """The operation failed without changing the lock and is safe to retry."""


class OutcomeUnknown(Exception):
    """A replacement may have changed the code; reconcile the lock state before retrying."""


class CodeSystem(Protocol):
    """Interface to the code system responsible for a physical lock.

    Both methods take the lock's identifier in that system and may raise
    LockUnknown or CodeSystemUnavailable. Treat codes as sensitive text:
    preserve leading zeroes and do not log them.
    """

    def current_code(self, lock_ref: str) -> AccessCode:
        """Return the code that currently opens the lock without changing it."""
        ...

    def new_code(self, lock_ref: str) -> AccessCode:
        """Invalidate the current code and return its replacement.

        Raise OutcomeUnknown if the change cannot be confirmed.
        """
        ...
