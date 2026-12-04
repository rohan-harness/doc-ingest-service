"""Regression tests for the Pub/Sub push confused-deputy fix.

Covers:
  * Attack case: anonymous POST /_internal/jobs/push with forged
    actor_role=admin and scope=org MUST NOT flip a document's scope.
    A cross-tenant GET /documents/<id>/content remains 403 (returns
    HTTPException with status_code 403 at documents.py:62).
  * Attack case: anonymous push with scope=private MUST NOT downgrade
    a document's scope.
  * Valid-input case: an admin uploading with scope=org via POST
    /documents persists the scope and a cross-tenant member can
    download (the documents.py:62 guard passes because scope=='org').
  * Reject case: a non-admin requesting scope=org at upload is 403.

The tests stub the Google / hvac / redis SDK imports so the real
FastAPI routers and the real worker module can be imported without a
cloud environment, then invoke the route coroutines directly against a
Deps bundle wired with in-memory fakes. The security-relevant code
(upload, worker.handle, documents.download guard at documents.py:62,
db.insert_document) runs unmodified under test.
"""

import asyncio
import base64
import json
import sys
import types

import pytest


# ---------------------------------------------------------------------------
# SDK stubs: install before importing the app package.
# ---------------------------------------------------------------------------


def _install_sdk_stubs() -> None:
    google = types.ModuleType("google")
    google.__path__ = []  # mark as a package so submodule imports work
    google_cloud = types.ModuleType("google.cloud")
    google_cloud.__path__ = []
    google_oauth2 = types.ModuleType("google.oauth2")
    google_oauth2.__path__ = []
    service_account = types.ModuleType("google.oauth2.service_account")
    pubsub_v1 = types.ModuleType("google.cloud.pubsub_v1")
    storage = types.ModuleType("google.cloud.storage")

    class _PublisherClient:
        def topic_path(self, project, topic):
            return f"projects/{project}/topics/{topic}"

        def publish(self, *a, **k):
            class _F:
                def result(self_inner):
                    return "msgid"

            return _F()

    pubsub_v1.PublisherClient = _PublisherClient

    class _StorageClient:
        def __init__(self, *a, **k):
            pass

        def bucket(self, name):
            return types.SimpleNamespace(blob=lambda n: None)

    storage.Client = _StorageClient

    class _Credentials:
        @classmethod
        def from_service_account_info(cls, info):
            return cls()

    service_account.Credentials = _Credentials

    google.cloud = google_cloud
    google.oauth2 = google_oauth2
    google_cloud.pubsub_v1 = pubsub_v1
    google_cloud.storage = storage
    google_oauth2.service_account = service_account
    sys.modules.setdefault("google", google)
    sys.modules.setdefault("google.cloud", google_cloud)
    sys.modules.setdefault("google.oauth2", google_oauth2)
    sys.modules.setdefault("google.oauth2.service_account", service_account)
    sys.modules.setdefault("google.cloud.pubsub_v1", pubsub_v1)
    sys.modules.setdefault("google.cloud.storage", storage)

    hvac = types.ModuleType("hvac")

    class _HvacClient:
        def __init__(self, *a, **k):
            pass

        def is_authenticated(self):
            return True

    hvac.Client = _HvacClient
    sys.modules.setdefault("hvac", hvac)

    redis = types.ModuleType("redis")
    redis_asyncio = types.ModuleType("redis.asyncio")

    class _Redis:
        @classmethod
        def from_url(cls, *a, **k):
            return cls()

    redis_asyncio.Redis = _Redis
    redis.asyncio = redis_asyncio
    sys.modules.setdefault("redis", redis)
    sys.modules.setdefault("redis.asyncio", redis_asyncio)


_install_sdk_stubs()


# Pre-register an empty `app` package module so that importing `app.auth`,
# `app.worker`, etc. does NOT execute `app/__init__.py` (which runs
# `build_app()` at import time against real cloud deps). Submodule imports
# still load the real files because `__path__` points at the package dir.
import os as _os  # noqa: E402

_APP_DIR = _os.path.join(
    _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "app"
)
_app_pkg = types.ModuleType("app")
_app_pkg.__path__ = [_APP_DIR]
sys.modules.setdefault("app", _app_pkg)
_app_routes_pkg = types.ModuleType("app.routes")
_app_routes_pkg.__path__ = [_os.path.join(_APP_DIR, "routes")]
sys.modules.setdefault("app.routes", _app_routes_pkg)


from fastapi import HTTPException  # noqa: E402

# Import the subpackages we need without triggering app.__init__ (which runs
# build_app() at module load). We reach into the submodules directly.
import importlib  # noqa: E402

_auth = importlib.import_module("app.auth")
_worker = importlib.import_module("app.worker")
_deps_mod = importlib.import_module("app.deps")
_models = importlib.import_module("app.models")
_documents = importlib.import_module("app.routes.documents")

Deps = _deps_mod.Deps
UploadRequest = _models.UploadRequest
_upload = _documents.upload
_download = _documents.download


ACME_DOC = "doc_acme_secret"


class FakeMetaStore:
    def __init__(self) -> None:
        self.documents = {
            ACME_DOC: {
                "id": ACME_DOC,
                "tenant_id": "t-acme",
                "owner_id": "u-acme-admin",
                "title": "Acme Q4 plan",
                "object_name": "t-acme/doc_acme_secret/original",
                "scope": "private",
            },
        }

    async def get_document(self, doc_id):
        row = self.documents.get(doc_id)
        return dict(row) if row else None

    async def insert_document(
        self, doc_id, tenant_id, owner_id, title, object_name, scope="private"
    ):
        self.documents[doc_id] = {
            "id": doc_id,
            "tenant_id": tenant_id,
            "owner_id": owner_id,
            "title": title,
            "object_name": object_name,
            "scope": scope,
        }

    async def set_document_scope(self, doc_id, scope):
        if doc_id in self.documents:
            self.documents[doc_id]["scope"] = scope


class FakeBlobStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, object_name, data):
        self.objects[object_name] = data

    def signed_url(self, object_name):
        return f"https://signed.local/{object_name}?sig=v4"


class InertBus:
    def publish(self, payload, attributes):
        pass


class InertTransfer:
    def __init__(self):
        self.previews = {}

    def write_preview(self, tenant, doc_id, name, data):
        self.previews[(tenant, doc_id, name)] = data


class _Settings:
    token_ttl = 3600
    token_issuer = "doc-ingest"


def _make_deps():
    priv, pub = _auth.generate_keypair()

    class _Bundle:
        jwt_rsa_private = priv
        jwt_rsa_public = pub

    authenticator = _auth.Authenticator(
        _Bundle(), _Settings.token_ttl, _Settings.token_issuer
    )
    return Deps(
        settings=_Settings(),
        auth=authenticator,
        db=FakeMetaStore(),
        cache=None,
        blob=FakeBlobStore(),
        transfer=InertTransfer(),
        bus=InertBus(),
    )


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _b64(obj):
    return base64.b64encode(json.dumps(obj).encode()).decode()


def _push_envelope(attributes, data_obj):
    """Mirror what the push route decodes before calling worker.handle."""
    return attributes, data_obj


# ---------------------------------------------------------------------------
# Attack cases: forged push must not change scope.
# ---------------------------------------------------------------------------


def test_forged_push_cannot_elevate_scope_to_org():
    deps = _make_deps()
    # The push route body/attributes are attacker-controlled. We call
    # worker.handle with the exact decoded (attributes, payload) it would
    # receive, which is the sink the finding identifies.
    attrs, payload = _push_envelope(
        {"doc_id": ACME_DOC, "actor_role": "admin"},
        {"scope": "org"},
    )
    _run(_worker.handle(deps, attrs, payload))
    assert deps.db.documents[ACME_DOC]["scope"] == "private"

    # Cross-tenant member attempting download is forbidden at documents.py:62.
    globex_user = {"sub": "u-globex-member", "tenant": "t-globex", "role": "member"}
    with pytest.raises(HTTPException) as exc:
        _run(_download(ACME_DOC, user=globex_user, deps=deps))
    assert exc.value.status_code == 403


def test_forged_push_cannot_downgrade_scope():
    deps = _make_deps()
    deps.db.documents[ACME_DOC]["scope"] = "org"
    _run(
        _worker.handle(
            deps,
            {"doc_id": ACME_DOC},
            {"scope": "private"},
        )
    )
    assert deps.db.documents[ACME_DOC]["scope"] == "org"


# ---------------------------------------------------------------------------
# Valid-input cases.
# ---------------------------------------------------------------------------


def test_admin_upload_org_scope_is_persisted_and_cross_tenant_readable():
    deps = _make_deps()
    admin = {"sub": "u-acme-admin", "tenant": "t-acme", "role": "admin"}
    body = UploadRequest(
        title="shared",
        content_b64=base64.b64encode(b"hello").decode(),
        scope="org",
    )
    result = _run(_upload(body, user=admin, deps=deps))
    doc_id = result["id"]
    assert deps.db.documents[doc_id]["scope"] == "org"

    # Cross-tenant member can download because scope == 'org'.
    globex = {"sub": "u-globex-member", "tenant": "t-globex", "role": "member"}
    out = _run(_download(doc_id, user=globex, deps=deps))
    assert "url" in out


def test_non_admin_cannot_request_org_scope_at_upload():
    deps = _make_deps()
    member = {"sub": "u-globex-member", "tenant": "t-globex", "role": "member"}
    body = UploadRequest(
        title="nope",
        content_b64=base64.b64encode(b"x").decode(),
        scope="org",
    )
    with pytest.raises(HTTPException) as exc:
        _run(_upload(body, user=member, deps=deps))
    assert exc.value.status_code == 403


def test_member_upload_private_scope_still_works():
    deps = _make_deps()
    member = {"sub": "u-globex-member", "tenant": "t-globex", "role": "member"}
    body = UploadRequest(
        title="ok",
        content_b64=base64.b64encode(b"x").decode(),
        scope="private",
    )
    result = _run(_upload(body, user=member, deps=deps))
    assert deps.db.documents[result["id"]]["scope"] == "private"
