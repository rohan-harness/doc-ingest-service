"""Regression tests for POST /sessions password verification.

These exercise the real wellknown.login coroutine without constructing the
full FastAPI app, because app/main.py builds live Vault / Postgres clients at
import time. The same approach is taken by the exploit harness.
"""

import asyncio
import importlib
import os
import sys
import types

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
APP_DIR = os.path.join(REPO, "app")
if REPO not in sys.path:
    sys.path.insert(0, REPO)


def _load_app_submodules():
    """Register empty 'app' and 'app.routes' packages so submodule relative
    imports resolve without executing app/__init__.py (which eagerly builds
    the FastAPI app and reads from Vault)."""
    if "app" not in sys.modules or not hasattr(sys.modules["app"], "__path__") \
            or len(sys.modules["app"].__path__) != 1 \
            or sys.modules["app"].__path__[0] != APP_DIR \
            or getattr(sys.modules["app"], "__spec__", None) is not None:
        pkg = types.ModuleType("app")
        pkg.__path__ = [APP_DIR]
        pkg.__package__ = "app"
        sys.modules["app"] = pkg
    if "app.routes" not in sys.modules:
        routes = types.ModuleType("app.routes")
        routes.__path__ = [os.path.join(APP_DIR, "routes")]
        routes.__package__ = "app.routes"
        sys.modules["app.routes"] = routes
    return (
        importlib.import_module("app.passwords"),
        importlib.import_module("app.models"),
        importlib.import_module("app.routes.wellknown"),
    )


passwords, models, wellknown = _load_app_submodules()


class FakeDB:
    def __init__(self, users):
        self._users = users

    async def get_user_by_email(self, email):
        return self._users.get(email)


class FakeAuth:
    def __init__(self):
        self.issued = []

    def issue(self, subject, tenant, role):
        self.issued.append((subject, tenant, role))
        return "test-token-for-" + subject


def _run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


def _call_login(email, password, users):
    body = models.LoginRequest(email=email, password=password)
    auth = FakeAuth()
    deps = types.SimpleNamespace(db=FakeDB(users), auth=auth)
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(wellknown.login(body, deps=deps)), auth
    finally:
        loop.close()


def test_attack_wrong_password_is_rejected():
    """Finding attack input: a known active admin email with any password must
    not receive a JWT. On the original vulnerable code this returned 200."""
    users = {
        "admin@globex.test": {
            "id": "u-globex-admin",
            "tenant_id": "t-globex",
            "email": "admin@globex.test",
            "role": "admin",
            "status": "active",
            "pw_hash": passwords.hash_password("the-real-password"),
        }
    }
    with pytest.raises(Exception) as exc:
        _call_login("admin@globex.test", "anything", users)
    assert getattr(exc.value, "status_code", None) == 401


def test_attack_null_pw_hash_is_rejected():
    """Seed data had pw_hash NULL. Login must still be refused."""
    users = {
        "admin@globex.test": {
            "id": "u-globex-admin",
            "tenant_id": "t-globex",
            "email": "admin@globex.test",
            "role": "admin",
            "status": "active",
            "pw_hash": None,
        }
    }
    with pytest.raises(Exception) as exc:
        _call_login("admin@globex.test", "anything", users)
    assert getattr(exc.value, "status_code", None) == 401


def test_unknown_email_is_rejected():
    users = {}
    with pytest.raises(Exception) as exc:
        _call_login("nobody@example.test", "anything", users)
    assert getattr(exc.value, "status_code", None) == 401


def test_valid_credentials_issue_token():
    """Normal input: correct email + password still returns a token with the
    user's id, tenant and role (unchanged response shape)."""
    users = {
        "member@acme.test": {
            "id": "u-acme-member",
            "tenant_id": "t-acme",
            "email": "member@acme.test",
            "role": "member",
            "status": "active",
            "pw_hash": passwords.hash_password("correct-horse"),
        }
    }
    resp, auth = _call_login("member@acme.test", "correct-horse", users)
    assert resp.access_token == "test-token-for-u-acme-member"
    assert resp.token_type == "bearer"
    assert auth.issued == [("u-acme-member", "t-acme", "member")]
