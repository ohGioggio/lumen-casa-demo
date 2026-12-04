"""Cifratura dei segreti a riposo (API key dei provider LLM)."""
from __future__ import annotations

import logging
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def _fernet() -> Fernet:
    key = get_settings().encryption_key
    if not key:
        # Comodo in sviluppo, ma le key cifrate non sopravvivono a un riavvio.
        log.warning("ENCRYPTION_KEY non impostata: uso una chiave temporanea (solo sviluppo)")
        key = Fernet.generate_key().decode()
    return Fernet(key.encode())


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("Impossibile decifrare il segreto: ENCRYPTION_KEY cambiata?") from exc


def last4(value: str) -> str:
    return value[-4:] if len(value) >= 4 else "****"
