"""Metadata store access (Cloud SQL / PostgreSQL).

All statements are parameterized. This layer holds tenants, users, documents,
share scopes and invites.
"""

import asyncpg


class MetaStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: asyncpg.Pool | None = None

    async def connect(self) -> None:
        self._pool = await asyncpg.create_pool(self._dsn, min_size=1, max_size=8)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()

    async def get_user(self, user_id: str) -> dict | None:
        row = await self._pool.fetchrow(
            "SELECT id, tenant_id, email, role, status FROM users WHERE id = $1",
            user_id,
        )
        return dict(row) if row else None

    async def get_user_by_email(self, email: str) -> dict | None:
        row = await self._pool.fetchrow(
            "SELECT id, tenant_id, email, role, status, pw_hash FROM users WHERE email = $1",
            email,
        )
        return dict(row) if row else None

    async def insert_document(
        self,
        doc_id: str,
        tenant_id: str,
        owner_id: str,
        title: str,
        object_name: str,
        scope: str = "private",
    ) -> None:
        await self._pool.execute(
            """INSERT INTO documents (id, tenant_id, owner_id, title, object_name, scope)
               VALUES ($1, $2, $3, $4, $5, $6)""",
            doc_id,
            tenant_id,
            owner_id,
            title,
            object_name,
            scope,
        )

    async def get_document(self, doc_id: str) -> dict | None:
        row = await self._pool.fetchrow(
            """SELECT id, tenant_id, owner_id, title, object_name, scope
               FROM documents WHERE id = $1""",
            doc_id,
        )
        return dict(row) if row else None

    async def list_documents(self, tenant_id: str, limit: int = 50) -> list[dict]:
        rows = await self._pool.fetch(
            """SELECT id, tenant_id, owner_id, title, scope
               FROM documents WHERE tenant_id = $1 ORDER BY created_at DESC LIMIT $2""",
            tenant_id,
            limit,
        )
        return [dict(r) for r in rows]

    async def set_document_scope(self, doc_id: str, scope: str) -> None:
        await self._pool.execute(
            "UPDATE documents SET scope = $1 WHERE id = $2", scope, doc_id
        )

    async def get_invite(self, token: str) -> dict | None:
        row = await self._pool.fetchrow(
            "SELECT token, tenant_id, role FROM invites WHERE token = $1",
            token,
        )
        return dict(row) if row else None

    async def assign_role(self, user_id: str, tenant_id: str, role: str) -> None:
        await self._pool.execute(
            "UPDATE users SET tenant_id = $1, role = $2 WHERE id = $3",
            tenant_id,
            role,
            user_id,
        )
