"""Document ingest, listing, download and preview."""

import base64
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response

from ..deps import Deps, current_user, get_deps
from ..models import DocumentView, UploadRequest

router = APIRouter()


def _new_doc_id() -> str:
    return "doc_" + secrets.token_hex(8)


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

    # Apply the requested sharing synchronously, while the authenticated user
    # context is still available. Broadening a document to the whole
    # organization is a privileged action, so it is only honored when the
    # authenticated caller's verified role is admin. The async worker is not
    # trusted to make this decision, because its message envelope is not
    # authenticated end-to-end and its attributes are attacker-controllable.
    requested_scope = body.scope
    if requested_scope == "org":
        if user.get("role") == "admin":
            await deps.db.set_document_scope(doc_id, "org")
        # Non-admin callers silently fall back to the insert default ('private').
    elif requested_scope in ("private", "tenant"):
        await deps.db.set_document_scope(doc_id, requested_scope)

    # Hand the document off to async processing (preview rendering). Privilege
    # decisions are not delegated to the worker, so no actor role or scope is
    # forwarded on the message.
    deps.bus.publish(
        {"doc_id": doc_id},
        {"doc_id": doc_id, "tenant_id": user["tenant"]},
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
    document = await deps.db.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=404, detail="not found")
    try:
        data = deps.transfer.read_preview(document["tenant_id"], doc_id, name)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="preview not rendered yet")
    return Response(content=data, media_type="application/octet-stream")
