"""Symmetric encryption helpers for sensitive user credentials at rest."""

import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken
import config


def _get_fernet() -> Fernet:
    raw = (config.ENCRYPTION_KEY or config.API_SECRET or "kizora-mira-default-secret").encode("utf-8")
    try:
        # If user already supplied a valid 32-byte urlsafe base64 Fernet key
        if len(raw) == 44:
            return Fernet(raw)
    except Exception:
        pass
    digest = hashlib.sha256(raw).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    token = _get_fernet().encrypt(plaintext.encode("utf-8"))
    return token.decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, Exception):
        return ""
