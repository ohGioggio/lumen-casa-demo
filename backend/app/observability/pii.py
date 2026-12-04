"""Redazione PII prima di salvare testo leggibile dall'admin.

Regex volutamente semplici e sostituibili: per nomi propri si può aggiungere
un NER (es. spaCy it_core_news_sm o Presidio) registrando un altro redattore.
"""
from __future__ import annotations

import hashlib
import hmac
import re

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("IBAN", re.compile(r"\bIT\d{2}[A-Z]\d{10}[0-9A-Z]{12}\b", re.IGNORECASE)),
    ("CODICE_FISCALE", re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b", re.IGNORECASE)),
    ("CARTA", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("TELEFONO", re.compile(r"(?:\+39[ ]?)?\b(?:3\d{2}|0\d{1,3})[ ]?\d{3,4}[ ]?\d{3,4}\b")),
]

# Indirizzi email aziendali pubblici: non sono PII del cliente
ALLOWLIST = re.compile(r"@lumencasa\.example$", re.IGNORECASE)
PUBLIC_NUMBERS = {"035 000 1234"}


def redact(text: str) -> str:
    out = text
    for label, pattern in PATTERNS:
        def _sub(m: re.Match[str], label: str = label) -> str:
            value = m.group(0)
            if label == "EMAIL" and ALLOWLIST.search(value):
                return value
            if label == "TELEFONO" and value.strip() in PUBLIC_NUMBERS:
                return value
            return f"[{label}]"

        out = pattern.sub(_sub, out)
    return out


def pseudonym(user_id: str) -> str:
    """Pseudonimo stabile: l'admin capisce che è lo stesso cliente, non chi è."""
    return "cliente-" + hashlib.sha256(user_id.encode()).hexdigest()[:6]


def normalize_phone(number: str) -> str:
    """'+39 347 123 4567', '347-1234567', '0039 3471234567' -> '+393471234567'."""
    digits = re.sub(r"[^\d+]", "", number.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not digits.startswith("+"):
        digits = "+39" + digits.lstrip("0") if digits.startswith("3") else "+39" + digits
    return digits


def caller_hash(number: str) -> str:
    """HMAC del numero: permette di cercare 'le chiamate dal numero X' senza salvarlo in chiaro."""
    from app.config import get_settings

    key = (get_settings().encryption_key or get_settings().jwt_secret).encode()
    return hmac.new(key, normalize_phone(number).encode(), hashlib.sha256).hexdigest()


def caller_hint(number: str) -> str:
    n = normalize_phone(number)
    return f"••• {n[-3:]}"
