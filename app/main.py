"""Application assembly and lifecycle.

Boot order is strict and fail-fast: resolve configuration, reach the secrets
backend and pull key material, then construct the dependency clients. If any
step cannot complete the process exits rather than serving in a degraded state.
Network-backed stores (metadata, coordinator) connect on the startup event.
"""

import contextlib

from fastapi import FastAPI

from . import config, secrets
from .auth import Authenticator
from .blobstore import BlobStore
from .bus import JobBus
from .cache import Coordinator
from .crypto import BlobCipher
from .db import MetaStore
from .deps import Deps
from .routes import documents, invites, pubsub, wellknown
from .transfer import TransferArea


def build_app() -> FastAPI:
    settings = config.load()
    bundle = secrets.fetch(settings)  # fail-fast: no keys, no service

    authenticator = Authenticator(bundle, settings.token_ttl, settings.token_issuer)
    cipher = BlobCipher(bundle.blob_key)
    blob = BlobStore(settings, cipher, sa_json=bundle.blob_sa_json)
    transfer = TransferArea(settings.xfer_mount)
    bus = JobBus(settings)
    db = MetaStore(settings.meta_dsn)
    cache = Coordinator(settings.cache_url)

    deps = Deps(
        settings=settings,
        auth=authenticator,
        db=db,
        cache=cache,
        blob=blob,
        transfer=transfer,
        bus=bus,
    )

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        await db.connect()
        await cache.connect()
        try:
            yield
        finally:
            await cache.close()
            await db.close()

    app = FastAPI(title="doc-ingest-service", lifespan=lifespan)
    app.state.deps = deps

    app.include_router(wellknown.router)
    app.include_router(documents.router)
    app.include_router(invites.router)
    app.include_router(pubsub.router)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    return app


app = build_app()
