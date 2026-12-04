"""Autenticazione demo + controllo ruoli.

Lo "switch" del frontend chiama /api/auth/demo-login e riceve un JWT firmato con
{sub, role}. Il backend è l'unica autorità: ogni route dichiara i ruoli ammessi
con require_role(...). Il frontend nasconde i menu, ma non decide nulla.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import get_settings

Role = Literal["user", "admin"]

# Utenti finti della demo
DEMO_USERS: dict[str, dict[str, str]] = {
    # numeri finti: in produzione arriverebbero dal canale (SIP, WhatsApp)
    "mario.rossi": {"role": "user", "display_name": "Mario Rossi", "phone": "+39 347 123 4567"},
    "giulia.bianchi": {"role": "user", "display_name": "Giulia Bianchi", "phone": "+39 333 765 4321"},
    "admin": {"role": "admin", "display_name": "Admin Lumen Casa"},
}

_bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


@dataclass(frozen=True)
class Principal:
    sub: str
    role: Role
    display_name: str


def issue_token(user_id: str) -> str:
    user = DEMO_USERS.get(user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Utente demo sconosciuto")
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "role": user["role"],
        "name": user["display_name"],
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str) -> Principal:
    try:
        data = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token non valido") from exc
    role = data.get("role")
    if role not in ("user", "admin"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Ruolo non valido")
    return Principal(sub=data["sub"], role=role, display_name=data.get("name", data["sub"]))


async def get_principal(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Autenticazione richiesta")
    return decode_token(creds.credentials)


def require_role(*roles: Role):
    """Dependency: 403 se il ruolo del token non è tra quelli ammessi."""

    async def checker(principal: Principal = Depends(get_principal)) -> Principal:
        if principal.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Operazione non consentita per il tuo ruolo")
        return principal

    return checker
