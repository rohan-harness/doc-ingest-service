"""Job worker invoked from the push subscription.

A job carries the document it refers to so that processing can render the
preview artifact asynchronously. The sharing scope is authorized and persisted
synchronously by the upload handler against the verified caller, so the worker
does not re-apply scope from message content it cannot authenticate.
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
