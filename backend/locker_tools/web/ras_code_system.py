import logging
import re

import httpx

from .booking.code_system import AccessCode, CodeSystemUnavailable, LockUnknown, OutcomeUnknown

logger = logging.getLogger(__name__)
# RAS answers 422 both for unknown locks and for locks of another account.
UNKNOWN_LOCK = 422
LOCK_ID = re.compile(r"[0-9]+")
ACCESS_CODE = re.compile(r"[0-9]{4}")
TIMEOUT_SECONDS = 10


class RasCodeSystem:
    """Euro-Locks RASLock API; the lock reference is the numeric RAS lock id."""

    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    @classmethod
    def connect(cls, base_url: str, api_key: str, transport: httpx.BaseTransport | None = None) -> "RasCodeSystem":
        return cls(httpx.Client(
            base_url=base_url, timeout=TIMEOUT_SECONDS, transport=transport,
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
        ))

    def current_code(self, lock_ref: str) -> AccessCode:
        lock_id = _lock_id(lock_ref)
        try:
            response = self._client.get(f"/lock/{lock_id}")
        except httpx.HTTPError as error:
            raise _unavailable(f"Reading lock {lock_id}", type(error).__name__) from None
        _reject_failure(response, lock_id, "Reading")
        code = _access_code(_json(response))
        if code is None:
            raise _unavailable(f"Reading lock {lock_id}", "unreadable lock")
        return code

    def new_code(self, lock_ref: str) -> AccessCode:
        lock_id = _lock_id(lock_ref)
        try:
            response = self._client.post("/lock/advancecodes", params={"lock_id": lock_id})
        # Only a failed connection proves RAS never received the request.
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
            raise _unavailable(f"Advancing lock {lock_id}", type(error).__name__) from None
        except httpx.HTTPError as error:
            raise _outcome_unknown(lock_id, type(error).__name__) from None
        # Only a client error proves RAS refused the advance; a redirect or server error may follow a done one.
        if not response.is_success and not response.is_client_error:
            raise _outcome_unknown(lock_id, f"status {response.status_code}")
        _reject_failure(response, lock_id, "Advancing")
        match _json(response):
            case [dict() as lock]:
                code = _access_code(lock)
            case _:
                code = None
        if code is None:
            raise _outcome_unknown(lock_id, "unreadable answer")
        return code


def _lock_id(lock_ref: str) -> str:
    if not LOCK_ID.fullmatch(lock_ref):
        raise LockUnknown(f"RAS lock references are numeric ids, not {lock_ref!r}.")
    return lock_ref


def _reject_failure(response: httpx.Response, lock_id: str, action: str) -> None:
    if response.status_code == UNKNOWN_LOCK:
        raise LockUnknown(f"RAS does not know lock {lock_id} for this account.")
    if not response.is_success:
        raise _unavailable(f"{action} lock {lock_id}", f"status {response.status_code}")


def _json(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def _access_code(lock: object) -> AccessCode | None:
    code = lock.get("current_access_code") if isinstance(lock, dict) else None
    # A number instead of text would have lost leading zeroes.
    return AccessCode(code) if isinstance(code, str) and ACCESS_CODE.fullmatch(code) else None


# Log only the lock id and the failure; RAS answers contain codes and the master code.
# Transport errors may quote the request headers, so callers pass only their type and drop the chain.
def _unavailable(action: str, reason: str) -> CodeSystemUnavailable:
    logger.warning("%s failed at RAS: %s", action, reason)
    return CodeSystemUnavailable(f"{action} failed at RAS: {reason}")


def _outcome_unknown(lock_id: str, reason: str) -> OutcomeUnknown:
    logger.warning("Advancing lock %s at RAS has an unknown outcome: %s", lock_id, reason)
    return OutcomeUnknown(f"Advancing lock {lock_id} at RAS has an unknown outcome: {reason}")
