import base64
import hashlib
import hmac
import logging
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from django.conf import settings
from django.db import DatabaseError, transaction
from django.http import Http404, HttpResponseNotAllowed, JsonResponse
from ninja import Router

from .models import SimulatedLock

logger = logging.getLogger(__name__)
router = Router(auth=None, tags=["ras-simulator"])
LOCKER_UID = re.compile(r"[A-Za-z0-9_-]{1,80}")
NONCE_BYTES = 12


def encrypt(code: str, key: bytes, locker_uid: str) -> str:
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, code.encode(), locker_uid.encode())
    return base64.b64encode(nonce + sealed).decode()


def decrypt(value: str, key: bytes, locker_uid: str) -> str:
    payload = base64.b64decode(value)
    return AESGCM(key).decrypt(payload[:NONCE_BYTES], payload[NONCE_BYTES:], locker_uid.encode()).decode()


def generate_code(locker_uid: str, key: bytes) -> str:
    with transaction.atomic():
        SimulatedLock.objects.bulk_create([SimulatedLock(lock_id=locker_uid)], ignore_conflicts=True)
        lock = SimulatedLock.objects.select_for_update().get(pk=locker_uid)
        previous = decrypt(lock.encrypted_code, key, locker_uid) if lock.encrypted_code else None
        code = previous
        while code == previous:
            code = f"{secrets.randbelow(1_000_000):06d}"
        lock.encrypted_code = encrypt(code, key, locker_uid)
        lock.version += 1
        lock.save(update_fields=["encrypted_code", "version"])
    return code


def _reply(status: int, body: dict) -> JsonResponse:
    response = JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    response["X-RAS-Simulator"] = "true"
    return response


def _authorised(request) -> bool:
    # Hash both sides so the comparison is constant-time regardless of length.
    expected = hashlib.sha256(f"Bearer {settings.RAS_SIMULATOR_TOKEN}".encode()).digest()
    supplied = hashlib.sha256(request.headers.get("Authorization", "").encode()).digest()
    return hmac.compare_digest(supplied, expected)


# Every method is routed here so a disabled simulator answers 404 before any 405.
@router.api_operation(["GET", "POST", "PUT", "PATCH", "DELETE"], "/locks/{locker_uid}/code", include_in_schema=False)
def new_code(request, locker_uid: str):
    if not settings.RAS_SIMULATOR_ENABLED:
        raise Http404
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if not _authorised(request):
        return _reply(401, {"code": "UNAUTHORISED", "error": "Simulator credentials required."})
    if not LOCKER_UID.fullmatch(locker_uid):
        return _reply(422, {"code": "INVALID_LOCKER_UID", "error": "Use 1-80 letters, digits, hyphens or underscores."})
    try:
        code = generate_code(locker_uid, bytes.fromhex(settings.RAS_SIMULATOR_KEY))
    except (DatabaseError, InvalidTag, ValueError) as error:
        logger.error("RAS simulator code generation failed: %s", type(error).__name__)
        return _reply(500, {
            "code": "SIMULATOR_FAILED",
            "error": "Code generation could not be confirmed. A new request generates another code.",
        })
    return _reply(200, {"lockerUid": locker_uid, "code": code})
