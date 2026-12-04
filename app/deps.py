"""Shared dependency container and request helpers."""

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from .auth import AuthError, Authenticator
from .blobstore import BlobStore
from .bus import JobBus
from .cache import Coordinator
from .db import MetaStore
from .transfer import TransferArea


_PUSH_REQUEST = google_requests.Request()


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


def verify_push_caller(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict:
    """Verify a Google-signed OIDC token on the Pub/Sub push endpoint.

    The push subscription is configured to attach an OIDC identity token issued
    by Google for the configured service account. The token's audience must
    match ``BUS_PUSH_AUD`` and its verified email must equal ``BUS_PUSH_SA``.
    All other callers are rejected.
    """

    deps: Deps = request.app.state.deps
    settings = deps.settings
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        claims = google_id_token.verify_oauth2_token(
            token, _PUSH_REQUEST, audience=settings.bus_push_audience
        )
    except Exception:
        raise HTTPException(status_code=401, detail="invalid push token")
    if not claims.get("email_verified"):
        raise HTTPException(status_code=401, detail="push token email not verified")
    if claims.get("email") != settings.bus_push_sa:
        raise HTTPException(status_code=401, detail="push token email not allowed")
    return claims
