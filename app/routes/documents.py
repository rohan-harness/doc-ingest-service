"""Document ingest, listing, download and preview."""

import base64
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response

from ..deps import Deps, current_user, get_deps
from ..models import DocumentView, UploadRequest

router = APIRouter()


def _new_doc_id() -> str:
    return "doc_" + secrets.token_hex(8)


# Rendered preview artifact names are produced by the worker and are plain
# filenames (no path separators, no traversal). Restricting `name` to this
# shape stops attacker-controlled absolute paths or `../` sequences from
# reaching the filesystem layer.
_PREVIEW_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


@router.post("/documents")
async def upload(
    body: UploadRequest,
    user: dict = Depends(current_user),
    deps: Deps = Depends(get_deps),
) -> dict:
    try:
        content = base64.b64decode(body.content_b64)
    except Exception:
        raise HTTPException(status_code=400, detail="content_b64 is not valid base64")

    doc_id = _new_doc_id()
    object_name = f"{user['tenant']}/{doc_id}/original"
    deps.blob.put(object_name, content)
    await deps.db.insert_document(
        doc_id, user["tenant"], user["sub"], body.title, object_name
    )

    # Hand the document off to async processing. The job carries the ingesting
    # actor's context so the worker can apply the requested sharing.
    deps.bus.publish(
        {"doc_id": doc_id, "scope": body.scope},
        {"doc_id": doc_id, "tenant_id": user["tenant"], "actor_role": user["role"]},
    )
    return {"id": doc_id, "status": "accepted"}


@router.get("/documents", response_model=list[DocumentView])
async def list_docs(
    user: dict = Depends(current_user),
    deps: Deps = Depends(get_deps),
) -> list[dict]:
    return await deps.db.list_documents(user["tenant"])


@router.get("/documents/{doc_id}/content")
async def download(
    doc_id: str,
    user: dict = Depends(current_user),
    deps: Deps = Depends(get_deps),
) -> dict:
    document = await deps.db.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="not found")
    if document["tenant_id"] != user["tenant"] and document["scope"] != "org":
        raise HTTPException(status_code=403, detail="forbidden")
    return {"url": deps.blob.signed_url(document["object_name"])}


@router.get("/documents/{doc_id}/preview")
async def preview(
    doc_id: str,
    name: str = "thumbnail.bin",
    user: dict = Depends(current_user),
    deps: Deps = Depends(get_deps),
) -> Response:
    if not _PREVIEW_NAME_RE.match(name) or ".." in name:
        raise HTTPException(status_code=400, detail="invalid preview name")
    document = await deps.db.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="not found")
    try:
        data = deps.transfer.read_preview(document["tenant_id"], doc_id, name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="preview not rendered yet")
    return Response(content=data, media_type="application/octet-stream")
