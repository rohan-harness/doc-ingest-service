"""Job worker invoked from the push subscription.

A job carries the document it refers to plus the context of the actor that
enqueued it (tenant and role), so that processing applies the same sharing the
actor asked for at ingest time without re-reading request state that no longer
exists by the time the job runs asynchronously.
"""


async def handle(deps, attributes: dict, payload: dict) -> None:
    doc_id = attributes.get("doc_id") or payload.get("doc_id")
    if not doc_id:
        return

    requested_scope = payload.get("scope", "private")

    document = await deps.db.get_document(doc_id)
    if document is None:
        return

    # Render a placeholder preview artifact into the shared transfer area.
    preview = f"preview::{document['title']}".encode()
    deps.transfer.write_preview(
        document["tenant_id"], doc_id, "thumbnail.bin", preview
    )

    # Apply the sharing the enqueuing actor asked for. Broadening a document to
    # the whole organization is a privileged action; the role must be
    # re-derived from the authoritative DB record of the document's owner
    # rather than trusted from untrusted message attributes.
    owner = await deps.db.get_user(document["owner_id"])
    actor_role = (owner or {}).get("role", "member")
    if requested_scope == "org" and actor_role == "admin":
        await deps.db.set_document_scope(doc_id, "org")
    elif requested_scope in ("private", "tenant"):
        await deps.db.set_document_scope(doc_id, requested_scope)
