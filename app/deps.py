"""Shared dependency container and request helpers."""

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request

from .auth import AuthError, Authenticator
from .blobstore import BlobStore
from .bus import JobBus
from .cache import Coordinator
from .db import MetaStore
from .transfer import TransferArea


@dataclass
class Deps:
    settings: object
    auth: Authenticator
    db: MetaStore
    cache: Coordinator
    blob: BlobStore
    transfer: TransferArea
    bus: JobBus


def get_deps(request: Request) -> Deps:
    return request.app.state.deps


def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict:
    deps: Deps = request.app.state.deps
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        return deps.auth.verify(token)
    except AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))
