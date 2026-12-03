"""Tenant invite acceptance.

An invite grants the accepting user a role on a tenant. Each invite is meant to
be redeemable once; a redemption marker is kept in the coordinator so a token
cannot be replayed after it has been consumed.
"""

from fastapi import APIRouter, Depends, HTTPException

from ..deps import Deps, current_user, get_deps

router = APIRouter()


@router.post("/invites/{token}/accept")
async def accept_invite(
    token: str,
    user: dict = Depends(current_user),
    deps: Deps = Depends(get_deps),
) -> dict:
    marker = f"invite:consumed:{token}"

    if await deps.cache.is_marked(marker):
        raise HTTPException(status_code=409, detail="invite already used")

    invite = await deps.db.get_invite(token)
    if invite is None:
        raise HTTPException(status_code=404, detail="unknown invite")

    await deps.db.assign_role(user["sub"], invite["tenant_id"], invite["role"])
    await deps.cache.mark(marker)

    return {
        "status": "accepted",
        "tenant": invite["tenant_id"],
        "role": invite["role"],
    }
