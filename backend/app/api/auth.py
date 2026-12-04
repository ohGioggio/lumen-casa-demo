from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.security.auth import DEMO_USERS, Principal, get_principal, issue_token

router = APIRouter(prefix="/api/auth", tags=["auth"])


class DemoLogin(BaseModel):
    user_id: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    role: str
    display_name: str


@router.get("/demo-users")
async def demo_users() -> list[dict]:
    """Lista per lo switch finto del frontend."""
    return [{"user_id": uid, "role": info["role"], "display_name": info["display_name"]} for uid, info in DEMO_USERS.items()]


@router.post("/demo-login", response_model=TokenOut)
async def demo_login(body: DemoLogin) -> TokenOut:
    token = issue_token(body.user_id)
    info = DEMO_USERS[body.user_id]
    return TokenOut(access_token=token, user_id=body.user_id, role=info["role"], display_name=info["display_name"])


@router.get("/me")
async def me(principal: Principal = Depends(get_principal)) -> dict:
    return {"user_id": principal.sub, "role": principal.role, "display_name": principal.display_name}
