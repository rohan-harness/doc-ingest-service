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

    invite = await deps.db.consume_invite_and_assign(token, user["sub"])
    if invite is None:
        # Either the token was never valid or the invite row has already been
        # consumed (atomic DELETE in consume_invite_and_assign). The database
        # is the source of truth, so treat both the same way the Redis
        # marker short-circuit above does.
        raise HTTPException(status_code=404, detail="unknown invite")

    await deps.cache.mark(marker)

    return {
        "status": "accepted",
        "tenant": invite["tenant_id"],
        "role": invite["role"],
    }
