import secrets

from cryptography.exceptions import InvalidTag
from django.db import OperationalError, transaction
from django.db.models import QuerySet

from ..booking.code_system import AccessCode, CodeSystemUnavailable, LockUnknown, OutcomeUnknown
from .encryption import decrypt, encrypt
from .models import SimulatedLock


class SimulatorCodeSystem:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("The simulator requires a 32-byte encryption key")
        self._key = key

    def provision_lock(self, lock_ref: str) -> None:
        """Create a simulated lock without changing its code if it already exists."""
        SimulatedLock.objects.get_or_create(
            lock_ref=lock_ref,
            defaults={"encrypted_code": encrypt(self._generate(), self._key, lock_ref)},
        )

    def current_code(self, lock_ref: str) -> AccessCode:
        try:
            lock = self._get_lock(SimulatedLock.objects.all(), lock_ref)
        except OperationalError as error:
            raise CodeSystemUnavailable from error
        return AccessCode(self._read(lock))

    def new_code(self, lock_ref: str) -> AccessCode:
        saved = False
        try:
            with transaction.atomic():
                lock = self._get_lock(SimulatedLock.objects.select_for_update(), lock_ref)
                previous = self._read(lock)
                while (replacement := self._generate()) == previous:
                    pass
                lock.encrypted_code = encrypt(replacement, self._key, lock_ref)
                lock.generation += 1
                lock.save(update_fields=["encrypted_code", "generation"])
                saved = True
                return replacement
        except OperationalError as error:
            if saved:
                raise OutcomeUnknown from error
            raise CodeSystemUnavailable from error

    def _read(self, lock: SimulatedLock) -> str:
        try:
            return decrypt(lock.encrypted_code, self._key, lock.lock_ref)
        # binascii and Unicode decoding errors are ValueErrors.
        except (ValueError, InvalidTag) as error:
            raise CodeSystemUnavailable from error

    @staticmethod
    def _get_lock(locks: QuerySet[SimulatedLock], lock_ref: str) -> SimulatedLock:
        try:
            return locks.get(lock_ref=lock_ref)
        except SimulatedLock.DoesNotExist as error:
            raise LockUnknown from error

    @staticmethod
    def _generate() -> AccessCode:
        return AccessCode(f"{secrets.randbelow(10_000):04d}")
