from collections.abc import Callable

import pytest

from locker_tools.web.booking.code_system import AccessCode, CodeSystem, LockUnknown
from locker_tools.web.code_simulator.simulator import SimulatorCodeSystem


class _DummyCodeSystem:
    def __init__(self, lock_ref: str) -> None:
        self._lock_ref = lock_ref
        self._code = AccessCode("0123")

    def current_code(self, lock_ref: str) -> AccessCode:
        if lock_ref != self._lock_ref:
            raise LockUnknown
        return self._code

    def new_code(self, lock_ref: str) -> AccessCode:
        previous = self.current_code(lock_ref)
        self._code = AccessCode("4567" if previous == "0123" else "0123")
        return self._code


def _make_simulator(lock_ref: str) -> CodeSystem:
    adapter = SimulatorCodeSystem(bytes(32))
    adapter.provision_lock(lock_ref)
    return adapter


@pytest.mark.parametrize(
    "make_code_system",
    [
        pytest.param(_DummyCodeSystem, id="dummy"),
        pytest.param(_make_simulator, id="simulator", marks=pytest.mark.django_db),
    ],
)
class TestCodeSystem:
    @pytest.fixture
    def lock(self, make_code_system: Callable[[str], CodeSystem]) -> tuple[CodeSystem, str]:
        lock_ref = "123"
        return make_code_system(lock_ref), lock_ref

    def test_reading_twice_returns_the_same_code(self, lock: tuple[CodeSystem, str]) -> None:
        code_system, lock_ref = lock
        original = code_system.current_code(lock_ref)

        assert code_system.current_code(lock_ref) == original

    def test_replacing_a_code_changes_which_code_is_current(self, lock: tuple[CodeSystem, str]) -> None:
        code_system, lock_ref = lock
        original = code_system.current_code(lock_ref)

        replacement = code_system.new_code(lock_ref)

        assert replacement != original
        assert code_system.current_code(lock_ref) == replacement
