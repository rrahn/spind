import json
import logging
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from locker_tools.web.booking.code_system import CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from locker_tools.web.ras_code_system import RasCodeSystem

# Field names follow RAS answers observed on the test account; every code value is synthetic.
RESPONSES = Path(__file__).parent / "ras_responses"
BASE_URL = "https://remote-locking.com/api"
API_KEY = "test-only-not-a-ras-key"
LOCK_ID = "394166"
Handler = Callable[[httpx.Request], httpx.Response]


def recorded(name: str) -> Any:
    return json.loads((RESPONSES / name).read_text())


def answer(status: int, body: object) -> Handler:
    return lambda request: httpx.Response(status, json=body)


def fail(error: type[httpx.TransportError]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error("no answer", request=request)
    return handler


class RasDouble:
    """Answers each request with the next scripted handler and records what was asked."""

    def __init__(self, *handlers: Handler) -> None:
        self.handlers = list(handlers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handlers.pop(0)(request)

    def code_system(self) -> RasCodeSystem:
        return RasCodeSystem.connect(BASE_URL, API_KEY, transport=httpx.MockTransport(self))


UNREACHABLE = [fail(httpx.ConnectError), fail(httpx.ConnectTimeout)]
REJECTED = [answer(401, {"message": "Unauthenticated."}), answer(429, {"message": "Too Many Attempts."})]


class TestCurrentCode:
    def test_reads_the_current_code_of_the_lock_with_the_api_key(self) -> None:
        ras = RasDouble(answer(200, recorded("lock.json")))

        assert ras.code_system().current_code(LOCK_ID) == "0427"
        [request] = ras.requests
        assert (request.method, str(request.url)) == ("GET", f"{BASE_URL}/lock/{LOCK_ID}")
        assert request.headers["Authorization"] == f"Bearer {API_KEY}"

    def test_lock_unknown_to_the_account_is_unknown(self) -> None:
        ras = RasDouble(answer(422, recorded("lock_unknown.json")))

        with pytest.raises(LockUnknown):
            ras.code_system().current_code(LOCK_ID)

    def test_non_numeric_reference_is_unknown_without_asking_ras(self) -> None:
        ras = RasDouble()

        with pytest.raises(LockUnknown):
            ras.code_system().current_code("../lock/394167")
        assert ras.requests == []

    @pytest.mark.parametrize("handler", [
        *UNREACHABLE,
        fail(httpx.ReadTimeout),
        answer(500, {"message": "Server Error"}),
        *REJECTED,
        lambda request: httpx.Response(200, text="<html>maintenance</html>"),
        answer(200, {**recorded("lock.json"), "current_access_code": 427}),
    ], ids=["connection", "connect-timeout", "read-timeout", "server-error", "unauthorized", "throttled", "not-json",
            "numeric-code"])
    def test_failed_or_unreadable_read_is_retryable(self, handler: Handler) -> None:
        with pytest.raises(CodeSystemUnavailable):
            RasDouble(handler).code_system().current_code(LOCK_ID)


class TestNewCode:
    def test_advances_the_lock_once_and_returns_its_new_current_code(self) -> None:
        ras = RasDouble(answer(200, recorded("advancecodes.json")))

        assert ras.code_system().new_code(LOCK_ID) == "2096"
        [request] = ras.requests
        assert (request.method, str(request.url)) == ("POST", f"{BASE_URL}/lock/advancecodes?lock_id={LOCK_ID}")
        assert request.headers["Authorization"] == f"Bearer {API_KEY}"

    def test_lock_unknown_to_the_account_is_unknown(self) -> None:
        with pytest.raises(LockUnknown):
            RasDouble(answer(422, recorded("lock_unknown.json"))).code_system().new_code(LOCK_ID)

    @pytest.mark.parametrize("handler", [*UNREACHABLE, *REJECTED],
                             ids=["connection", "connect-timeout", "unauthorized", "throttled"])
    def test_request_that_never_took_effect_is_retryable(self, handler: Handler) -> None:
        with pytest.raises(CodeSystemUnavailable):
            RasDouble(handler).code_system().new_code(LOCK_ID)

    @pytest.mark.parametrize("handler", [
        fail(httpx.ReadTimeout),
        fail(httpx.RemoteProtocolError),
        answer(502, {"message": "Bad Gateway"}),
        lambda request: httpx.Response(303, headers={"Location": f"{BASE_URL}/lock/{LOCK_ID}"}),
        lambda request: httpx.Response(200, text="<html>maintenance</html>"),
        answer(200, []),
        answer(200, recorded("lock.json")),
    ], ids=["read-timeout", "dropped", "server-error", "redirect", "not-json", "empty", "not-a-list"])
    def test_advance_without_a_definite_answer_has_an_unknown_outcome(self, handler: Handler) -> None:
        ras = RasDouble(handler)

        with pytest.raises(OutcomeUnknown):
            ras.code_system().new_code(LOCK_ID)
        assert len(ras.requests) == 1


class TestSecrecy:
    def test_failures_never_log_codes_or_the_api_key(self, caplog: pytest.LogCaptureFixture) -> None:
        unreadable = {**recorded("lock.json"), "current_access_code": 427}
        ras = RasDouble(answer(200, unreadable), answer(200, [unreadable]), answer(200, recorded("lock.json")))
        caplog.set_level(logging.DEBUG)

        with pytest.raises(CodeSystemUnavailable):
            ras.code_system().current_code(LOCK_ID)
        with pytest.raises(OutcomeUnknown):
            ras.code_system().new_code(LOCK_ID)
        ras.code_system().current_code(LOCK_ID)

        for secret in ("0427", "8813", "2096", "31415926", API_KEY):
            assert secret not in caplog.text

    @pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout, httpx.LocalProtocolError])
    def test_transport_errors_never_carry_the_api_key(self, error: type[httpx.TransportError], caplog: pytest.LogCaptureFixture) -> None:
        def leaking(request: httpx.Request) -> httpx.Response:
            raise error(f"bad header {request.headers['Authorization']}", request=request)
        ras = RasDouble(leaking, leaking)
        caplog.set_level(logging.DEBUG)

        with pytest.raises(CodeSystemUnavailable) as read:
            ras.code_system().current_code(LOCK_ID)
        with pytest.raises((CodeSystemUnavailable, OutcomeUnknown)) as advance:
            ras.code_system().new_code(LOCK_ID)

        for failure in (read, advance):
            assert API_KEY not in "".join(traceback.format_exception(failure.value))
        assert API_KEY not in caplog.text
