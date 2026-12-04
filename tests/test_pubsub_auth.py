"""Regression tests for the Pub/Sub push authentication fix."""

import asyncio
import types

import pytest
from fastapi import HTTPException

from app import deps as deps_mod
from app import worker


class _StubSettings:
    bus_push_audience = "https://push.example/_internal/jobs/push"
    bus_push_sa = "push-sa@proj.iam.gserviceaccount.com"


class _StubRequest:
    def __init__(self, deps):
        self.app = types.SimpleNamespace(state=types.SimpleNamespace(deps=deps))


def _make_deps():
    return types.SimpleNamespace(settings=_StubSettings())


def test_push_caller_rejects_missing_bearer():
    request = _StubRequest(_make_deps())
    with pytest.raises(HTTPException) as exc:
        deps_mod.verify_push_caller(request=request, authorization=None)
    assert exc.value.status_code == 401


def test_push_caller_rejects_wrong_audience(monkeypatch):
    def fake_verify(token, req, audience=None):
        raise ValueError("audience mismatch")

    monkeypatch.setattr(deps_mod.google_id_token, "verify_oauth2_token", fake_verify)
    request = _StubRequest(_make_deps())
    with pytest.raises(HTTPException) as exc:
        deps_mod.verify_push_caller(request=request, authorization="Bearer t")
    assert exc.value.status_code == 401


def test_push_caller_rejects_wrong_email(monkeypatch):
    monkeypatch.setattr(
        deps_mod.google_id_token,
        "verify_oauth2_token",
        lambda token, req, audience=None: {
            "email": "other@example.test",
            "email_verified": True,
        },
    )
    request = _StubRequest(_make_deps())
    with pytest.raises(HTTPException) as exc:
        deps_mod.verify_push_caller(request=request, authorization="Bearer t")
    assert exc.value.status_code == 401


def test_push_caller_accepts_valid_token(monkeypatch):
    monkeypatch.setattr(
        deps_mod.google_id_token,
        "verify_oauth2_token",
        lambda token, req, audience=None: {
            "email": _StubSettings.bus_push_sa,
            "email_verified": True,
            "aud": audience,
        },
    )
    request = _StubRequest(_make_deps())
    claims = deps_mod.verify_push_caller(request=request, authorization="Bearer t")
    assert claims["email"] == _StubSettings.bus_push_sa


class _FakeDB:
    def __init__(self, document, owner):
        self._doc = dict(document)
        self._owner = owner
        self.set_calls = []

    async def get_document(self, doc_id):
        return dict(self._doc) if self._doc.get("id") == doc_id else None

    async def get_user(self, user_id):
        if self._owner and self._owner.get("id") == user_id:
            return dict(self._owner)
        return None

    async def set_document_scope(self, doc_id, scope):
        self.set_calls.append((doc_id, scope))
        if self._doc.get("id") == doc_id:
            self._doc["scope"] = scope


class _FakeTransfer:
    def write_preview(self, tenant_id, doc_id, name, data):
        pass


def _make_worker_deps(document, owner):
    return types.SimpleNamespace(db=_FakeDB(document, owner), transfer=_FakeTransfer())


def test_worker_ignores_forged_actor_role_attribute():
    doc = {"id": "d1", "tenant_id": "t-b", "owner_id": "u-member", "title": "x"}
    owner = {"id": "u-member", "tenant_id": "t-b", "role": "member"}
    deps = _make_worker_deps(doc, owner)

    asyncio.run(
        worker.handle(deps, {"doc_id": "d1", "actor_role": "admin"}, {"scope": "org"})
    )

    assert ("d1", "org") not in deps.db.set_calls


def test_worker_honors_admin_owner_from_db():
    doc = {"id": "d2", "tenant_id": "t-a", "owner_id": "u-admin", "title": "y"}
    owner = {"id": "u-admin", "tenant_id": "t-a", "role": "admin"}
    deps = _make_worker_deps(doc, owner)

    asyncio.run(
        worker.handle(deps, {"doc_id": "d2", "actor_role": "member"}, {"scope": "org"})
    )

    assert ("d2", "org") in deps.db.set_calls
