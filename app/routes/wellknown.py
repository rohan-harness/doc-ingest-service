"""Discovery + session endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import Deps, get_deps
from ..models import LoginRequest, TokenResponse
from ..passwords import dummy_verify, verify_password

router = APIRouter()


@router.get("/.well-known/jwks.json")
async def jwks(deps: Deps = Depends(get_deps)) -> dict:
    return deps.auth.jwks()


@router.post("/sessions", response_model=TokenResponse)
async def login(body: LoginRequest, deps: Deps = Depends(get_deps)) -> TokenResponse:
    user = await deps.db.get_user_by_email(body.email)
    # Always run a password verification so timing does not reveal whether the
    # email exists, the account is inactive, or pw_hash is NULL / malformed.
    if user is None or user.get("status") != "active":
        dummy_verify(body.password)
        raise HTTPException(status_code=401, detail="invalid credentials")
    stored_hash = user.get("pw_hash")
    if not stored_hash or not verify_password(body.password, stored_hash):
        if not stored_hash:
            dummy_verify(body.password)
        raise HTTPException(status_code=401, detail="invalid credentials")
    token = deps.auth.issue(user["id"], user["tenant_id"], user["role"])
    return TokenResponse(access_token=token)
