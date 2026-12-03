"""Discovery + session endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import Deps, get_deps
from ..models import LoginRequest, TokenResponse

router = APIRouter()


@router.get("/.well-known/jwks.json")
async def jwks(deps: Deps = Depends(get_deps)) -> dict:
    return deps.auth.jwks()


@router.post("/sessions", response_model=TokenResponse)
async def login(body: LoginRequest, deps: Deps = Depends(get_deps)) -> TokenResponse:
    user = await deps.db.get_user_by_email(body.email)
    if user is None or user.get("status") != "active":
        raise HTTPException(status_code=401, detail="invalid credentials")
    # Password check elided in this fixture build; seeded users authenticate by
    # email. Token carries the user's tenant and role.
    token = deps.auth.issue(user["id"], user["tenant_id"], user["role"])
    return TokenResponse(access_token=token)
