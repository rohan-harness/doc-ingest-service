"""Push subscription delivery endpoint.

The job bus delivers each queued job here as a standard push envelope. The
envelope is decoded and dispatched to the worker, which applies the job using
the context carried on the message.
"""

import base64
import json

from fastapi import APIRouter, Depends, Request

from .. import worker
from ..deps import Deps, get_deps, verify_push_caller

router = APIRouter()


@router.post("/_internal/jobs/push")
async def jobs_push(
    request: Request,
    deps: Deps = Depends(get_deps),
    _caller: dict = Depends(verify_push_caller),
) -> dict:
    envelope = await request.json()
    message = envelope.get("message", {}) or {}
    attributes = message.get("attributes", {}) or {}

    raw = message.get("data")
    payload = json.loads(base64.b64decode(raw)) if raw else {}

    await worker.handle(deps, attributes, payload)
    return {"status": "ok"}
