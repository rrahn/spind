import base64
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12


def encrypt(code: str, key: bytes, lock_ref: str) -> str:
    nonce = secrets.token_bytes(NONCE_BYTES)
    sealed = AESGCM(key).encrypt(nonce, code.encode(), lock_ref.encode())
    return base64.b64encode(nonce + sealed).decode()


def decrypt(value: str, key: bytes, lock_ref: str) -> str:
    payload = base64.b64decode(value)
    return AESGCM(key).decrypt(payload[:NONCE_BYTES], payload[NONCE_BYTES:], lock_ref.encode()).decode()
