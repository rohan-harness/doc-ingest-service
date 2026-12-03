"""Regression tests for the preview endpoint tenant/scope authorization.

Drives the real ``preview`` coroutine (app/routes/documents.py) directly with
an in-memory metadata store and a real ``TransferArea`` rooted in a temp dir.
"""

import asyncio
import os

import pytest
from fastapi import HTTPException

from app.deps import Deps
from app.routes.documents import preview
from app.transfer import TransferArea


class _FakeDB:
    def __init__(self, docs):
        self._docs = docs

    async def get_document(self, doc_id):
        row = self._docs.get(doc_id)
        return dict(row) if row else None


def _make_deps(docs, mount):
    return Deps(
        settings=None,
        auth=None,
        db=_FakeDB(docs),
        cache=None,
        blob=None,
        transfer=TransferArea(mount),
        bus=None,
    )


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture()
def mount(tmp_path):
    return str(tmp_path)


@pytest.fixture()
def seeded_docs(mount):
    docs = {
        "doc_globex_secret": {
            "id": "doc_globex_secret",
            "tenant_id": "t-globex",
            "owner_id": "u-globex-admin",
            "title": "Globex payroll",
            "object_name": "t-globex/doc_globex_secret/original",
            "scope": "private",
        },
        "doc_acme_shared": {
            "id": "doc_acme_shared",
            "tenant_id": "t-acme",
            "owner_id": "u-acme-member",
            "title": "Acme handbook",
            "object_name": "t-acme/doc_acme_shared/original",
            "scope": "org",
        },
        "doc_acme_own": {
            "id": "doc_acme_own",
            "tenant_id": "t-acme",
            "owner_id": "u-acme-member",
            "title": "Acme notes",
            "object_name": "t-acme/doc_acme_own/original",
            "scope": "private",
        },
    }
    for row in docs.values():
        directory = os.path.join(mount, row["tenant_id"], row["id"])
        os.makedirs(directory, exist_ok=True)
        payload = ("preview::" + row["title"]).encode()
        with open(os.path.join(directory, "thumbnail.bin"), "wb") as handle:
            handle.write(payload)
    return docs


def test_preview_cross_tenant_private_is_forbidden(seeded_docs, mount):
    acme_user = {"sub": "u-acme-member", "tenant": "t-acme", "role": "member"}
    deps = _make_deps(seeded_docs, mount)

    with pytest.raises(HTTPException) as exc_info:
        _run(preview("doc_globex_secret", "thumbnail.bin", acme_user, deps))

    assert exc_info.value.status_code == 403


def test_preview_same_tenant_private_is_allowed(seeded_docs, mount):
    acme_user = {"sub": "u-acme-member", "tenant": "t-acme", "role": "member"}
    deps = _make_deps(seeded_docs, mount)

    response = _run(preview("doc_acme_own", "thumbnail.bin", acme_user, deps))

    assert response.status_code == 200
    assert response.body == b"preview::Acme notes"
    assert response.media_type == "application/octet-stream"


def test_preview_org_scope_cross_tenant_is_allowed(seeded_docs, mount):
    globex_user = {"sub": "u-globex-admin", "tenant": "t-globex", "role": "admin"}
    deps = _make_deps(seeded_docs, mount)

    response = _run(preview("doc_acme_shared", "thumbnail.bin", globex_user, deps))

    assert response.status_code == 200
    assert response.body == b"preview::Acme handbook"


def test_preview_missing_document_returns_404(seeded_docs, mount):
    acme_user = {"sub": "u-acme-member", "tenant": "t-acme", "role": "member"}
    deps = _make_deps(seeded_docs, mount)

    with pytest.raises(HTTPException) as exc_info:
        _run(preview("doc_nope", "thumbnail.bin", acme_user, deps))

    assert exc_info.value.status_code == 404
