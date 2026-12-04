"""Regression tests for invite single-use enforcement.

Drives accept_invite directly with in-memory fakes that model the invites
and users rows plus the Redis marker. Asserts that first redemption still
behaves as before (200 shape, role assignment, marker written), and that a
second call after the marker is dropped (TTL expiry / eviction / flush /
failover) is rejected because the DB row was consumed atomically.
"""

import asyncio

import pytest
from fastapi import HTTPException

from app.routes.invites import accept_invite


class FakeCache:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def is_marked(self, key: str) -> bool:
        return key in self.store

    async def mark(self, key: str, ttl: int = 86400) -> None:
        self.store[key] = "1"

    def drop(self, key: str) -> None:
        self.store.pop(key, None)


class FakeDB:
    def __init__(self, invites: dict, users: dict) -> None:
        self.invites = dict(invites)
        self.users = dict(users)

    # Pre-patch API, kept so this test runs against the original code too.
    async def get_invite(self, token: str):
        invite = self.invites.get(token)
        if invite is None:
            return None
        return {"token": token, "tenant_id": invite["tenant_id"], "role": invite["role"]}

    async def assign_role(self, user_id: str, tenant_id: str, role: str) -> None:
        self.users[user_id] = {
            **self.users.get(user_id, {"id": user_id}),
            "tenant_id": tenant_id,
            "role": role,
        }

    # Post-patch API: atomic DELETE + role assignment.
    async def consume_invite_and_assign(self, token: str, user_id: str):
        invite = self.invites.pop(token, None)
        if invite is None:
            return None
        self.users[user_id] = {
            **self.users.get(user_id, {"id": user_id}),
            "tenant_id": invite["tenant_id"],
            "role": invite["role"],
        }
        return {
            "token": token,
            "tenant_id": invite["tenant_id"],
            "role": invite["role"],
        }


class FakeDeps:
    def __init__(self, db: FakeDB, cache: FakeCache) -> None:
        self.db = db
        self.cache = cache


def _run(coro):
    return asyncio.run(coro)


def _make_deps():
    db = FakeDB(
        invites={"inv-acme-member": {"tenant_id": "t-acme", "role": "member"}},
        users={
            "u-globex-member": {"id": "u-globex-member", "tenant_id": "t-globex", "role": "member"},
        },
    )
    return FakeDeps(db=db, cache=FakeCache()), db


def test_first_redemption_assigns_role_and_returns_expected_shape():
    deps, db = _make_deps()
    user = {"sub": "u-globex-member"}

    result = _run(accept_invite("inv-acme-member", user=user, deps=deps))

    assert result == {"status": "accepted", "tenant": "t-acme", "role": "member"}
    assert "inv-acme-member" not in db.invites
    assert db.users["u-globex-member"]["tenant_id"] == "t-acme"
    assert db.users["u-globex-member"]["role"] == "member"
    assert deps.cache.store.get("invite:consumed:inv-acme-member") == "1"


def test_replay_after_marker_is_lost_is_rejected_and_does_not_reassign():
    deps, db = _make_deps()
    user_a = {"sub": "u-globex-member"}
    user_b = {"sub": "u-other"}
    db.users["u-other"] = {"id": "u-other", "tenant_id": "t-other", "role": "member"}

    _run(accept_invite("inv-acme-member", user=user_a, deps=deps))

    deps.cache.drop("invite:consumed:inv-acme-member")
    assert "invite:consumed:inv-acme-member" not in deps.cache.store

    with pytest.raises(HTTPException) as excinfo:
        _run(accept_invite("inv-acme-member", user=user_b, deps=deps))
    assert excinfo.value.status_code == 404

    assert db.users["u-other"]["tenant_id"] == "t-other"
    assert db.users["u-other"]["role"] == "member"
