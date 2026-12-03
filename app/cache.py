"""Redis-backed coordination: idempotency markers, one-shot tokens, quotas."""

import redis.asyncio as redis


class Coordinator:
    def __init__(self, url: str) -> None:
        self._url = url
        self._client: redis.Redis | None = None

    async def connect(self) -> None:
        self._client = redis.from_url(self._url, decode_responses=True)
        await self._client.ping()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def is_marked(self, key: str) -> bool:
        return (await self._client.get(key)) is not None

    async def mark(self, key: str, ttl: int = 86400) -> None:
        await self._client.set(key, "1", ex=ttl)
