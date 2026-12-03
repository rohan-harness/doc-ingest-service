"""Job worker invoked from the push subscription.

A job carries the document it refers to so the worker can perform the
asynchronous, non-privileged processing for it (currently a placeholder
preview render). Any privileged decisions (document sharing / scope) are
taken synchronously at ingest time where the authenticated user context
is available; the worker does not use message attributes to grant
privilege.
"""


async def handle(deps, attributes: dict, payload: dict) -> None:
    doc_id = attributes.get("doc_id") or payload.get("doc_id")
    if not doc_id:
        return

    document = await deps.db.get_document(doc_id)
    if document is None:
        return

    # Render a placeholder preview artifact into the shared transfer area.
    preview = f"preview::{document['title']}".encode()
    deps.transfer.write_preview(
        document["tenant_id"], doc_id, "thumbnail.bin", preview
    )

    # Sharing (document scope) is a privileged decision. It is made
    # synchronously at upload time while the authenticated user context is
    # still available (see app/routes/documents.py). The push envelope is not
    # authenticated end-to-end at this layer and its `actor_role` /
    # `scope` attributes are attacker-controllable, so the worker does not
    # use them to change document scope.
