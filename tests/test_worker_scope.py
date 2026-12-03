"""Regression tests for the push-worker scope-trust vulnerability."""

import asyncio
import types

from app import worker
from app.routes import documents as documents_route


class _FakeDB:
    def __init__(self, seed=None):
        self.documents = dict(seed or {})

    async def get_document(self, doc_id):
        d = self.documents.get(doc_id)
        return dict(d) if d else None

    async def set_document_scope(self, doc_id, scope):
        if doc_id in self.documents:
            self.documents[doc_id]["scope"] = scope

    async def insert_document(self, doc_id, tenant_id, owner_id, title, object_name):
        self.documents[doc_id] = {
            "id": doc_id,
            "tenant_id": tenant_id,
            "owner_id": owner_id,
            "title": title,
            "object_name": object_name,
            "scope": "private",
        }


class _FakeTransfer:
    def __init__(self):
        self.writes = []

    def write_preview(self, tenant_id, doc_id, name, data):
        self.writes.append((tenant_id, doc_id, name, data))


class _FakeBlob:
    def __init__(self):
        self.objects = {}

    def put(self, object_name, data):
        self.objects[object_name] = data


class _FakeBus:
    def __init__(self):
        self.calls = []

    def publish(self, payload, attributes):
        self.calls.append((payload, attributes))


def _make_deps(db=None, transfer=None, blob=None, bus=None):
    return types.SimpleNamespace(
        db=db or _FakeDB(),
        transfer=transfer or _FakeTransfer(),
        blob=blob or _FakeBlob(),
        bus=bus or _FakeBus(),
    )


def test_worker_does_not_broaden_scope_from_message_attributes():
    db = _FakeDB({
        "doc_victim": {
            "id": "doc_victim",
            "tenant_id": "t-victim",
            "owner_id": "u-victim",
            "title": "payroll",
            "object_name": "t-victim/doc_victim/original",
            "scope": "private",
        }
    })
    deps = _make_deps(db=db)

    asyncio.run(
        worker.handle(
            deps,
            {"doc_id": "doc_victim", "actor_role": "admin", "tenant_id": "t-attacker"},
            {"scope": "org"},
        )
    )

    assert db.documents["doc_victim"]["scope"] == "private"


def test_worker_still_renders_preview_for_valid_job():
    db = _FakeDB({
        "doc_ok": {
            "id": "doc_ok",
            "tenant_id": "t-acme",
            "owner_id": "u-1",
            "title": "notes",
            "object_name": "t-acme/doc_ok/original",
            "scope": "private",
        }
    })
    transfer = _FakeTransfer()
    deps = _make_deps(db=db, transfer=transfer)

    asyncio.run(
        worker.handle(
            deps,
            {"doc_id": "doc_ok", "tenant_id": "t-acme", "actor_role": "member"},
            {},
        )
    )

    assert transfer.writes == [("t-acme", "doc_ok", "thumbnail.bin", b"preview::notes")]
    assert db.documents["doc_ok"]["scope"] == "private"


def test_worker_ignores_payload_scope_change_for_non_privileged():
    db = _FakeDB({
        "doc_x": {
            "id": "doc_x",
            "tenant_id": "t-acme",
            "owner_id": "u-1",
            "title": "x",
            "object_name": "t-acme/doc_x/original",
            "scope": "private",
        }
    })
    deps = _make_deps(db=db)

    asyncio.run(
        worker.handle(
            deps,
            {"doc_id": "doc_x", "actor_role": "member"},
            {"scope": "tenant"},
        )
    )
    assert db.documents["doc_x"]["scope"] == "private"


def _run_upload(user, body_scope):
    import base64 as _b64

    from app.models import UploadRequest

    db = _FakeDB()
    blob = _FakeBlob()
    bus = _FakeBus()
    deps = _make_deps(db=db, blob=blob, bus=bus)
    body = UploadRequest(
        title="t", content_b64=_b64.b64encode(b"hello").decode(), scope=body_scope
    )
    result = asyncio.run(documents_route.upload(body=body, user=user, deps=deps))
    doc_id = result["id"]
    return db, bus, doc_id


def test_upload_admin_org_scope_applied_synchronously():
    admin = {"sub": "u-admin", "tenant": "t-acme", "role": "admin"}
    db, bus, doc_id = _run_upload(admin, "org")
    assert db.documents[doc_id]["scope"] == "org"
    assert bus.calls
    payload, attrs = bus.calls[0]
    assert "scope" not in payload
    assert "actor_role" not in attrs


def test_upload_nonadmin_org_scope_denied_silently():
    member = {"sub": "u-m", "tenant": "t-acme", "role": "member"}
    db, _bus, doc_id = _run_upload(member, "org")
    assert db.documents[doc_id]["scope"] == "private"


def test_upload_private_and_tenant_scopes_applied():
    member = {"sub": "u-m", "tenant": "t-acme", "role": "member"}
    db, _bus, doc_id = _run_upload(member, "tenant")
    assert db.documents[doc_id]["scope"] == "tenant"
    db2, _b2, doc_id2 = _run_upload(member, "private")
    assert db2.documents[doc_id2]["scope"] == "private"
