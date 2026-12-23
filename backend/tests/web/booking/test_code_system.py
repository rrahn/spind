from collections.abc import Callable

import httpx
import pytest

from locker_tools.web.booking.code_system import AccessCode, CodeSystem, LockUnknown
from locker_tools.web.code_simulator.simulator import SimulatorCodeSystem
from locker_tools.web.ras_code_system import RasCodeSystem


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


class _RasFake:
    """Serves the RAS lock read and advance endpoints for one lock, advancing through a fixed code sequence."""

    def __init__(self, lock_id: str) -> None:
        self._lock_path = f"/api/lock/{lock_id}"
        self._lock_id = lock_id
        self._codes = ["0427", "2096", "6731"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == self._lock_path:
            return httpx.Response(200, json=self._lock())
        advance = ("POST", "/api/lock/advancecodes", self._lock_id)
        if (request.method, request.url.path, request.url.params.get("lock_id")) == advance:
            self._codes.append(self._codes.pop(0))
            return httpx.Response(200, json=[self._lock()])
        return httpx.Response(422, json={"message": "You do not have permission to access this lock or it does not exist."})

    def _lock(self) -> dict[str, object]:
        return {"id": int(self._lock_id), "current_access_code": self._codes[0], "next_access_code": self._codes[1]}


def _make_ras(lock_ref: str) -> CodeSystem:
    return RasCodeSystem.connect("https://remote-locking.com/api", "test-only", transport=httpx.MockTransport(_RasFake(lock_ref)))


@pytest.mark.parametrize(
    "make_code_system",
    [
        pytest.param(_DummyCodeSystem, id="dummy"),
        pytest.param(_make_simulator, id="simulator", marks=pytest.mark.django_db),
        pytest.param(_make_ras, id="ras"),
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
