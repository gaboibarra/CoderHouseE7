"""Redis Streams para cola y hash persistente para cada trabajo.

El endpoint solo hace operaciones Redis; el cómputo vive en un worker.
Las transiciones de aprobación se protegen con WATCH/MULTI para evitar duplicados.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import WatchError

from app.config import AppConfig
from app.policy import terminal_status


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def job_key(job_id: str) -> str:
    return f"e7:job:{job_id}"


def _decode_job(row: dict[str, str]) -> dict[str, Any]:
    """Los campos complejos se serializan en JSON para que los lea FastAPI."""
    result: dict[str, Any] = dict(row)
    for field in ("approval_requested", "validation", "route_history"):
        raw = row.get(field)
        result[field] = json.loads(raw) if raw else None
    for field in ("error", "result", "publication_status", "batch_id"):
        result[field] = row.get(field) or None
    return result


class JobStore:
    def __init__(self, redis: Redis, config: AppConfig):
        self.redis, self.config = redis, config

    async def submit(self, question: str, action: str, batch_id: str | None = None) -> dict[str, str]:
        job_id = str(uuid.uuid4())
        now = utcnow()
        data = {
            "job_id": job_id,
            "question": question,
            "action": action,
            "batch_id": batch_id or "",
            "status": "PENDING",
            "created_at": now,
            "updated_at": now,
            "result": "",
            "error": "",
            "approval_requested": "",
            "validation": "",
            "route_history": "",
            "publication_status": "",
        }
        async with self.redis.pipeline(transaction=True) as pipe:
            pipe.hset(job_key(job_id), mapping=data)
            pipe.xadd(self.config.stream_name, {"job_id": job_id, "kind": "start"})
            await pipe.execute()
        return {"job_id": job_id, "status": "PENDING"}

    async def get(self, job_id: str) -> dict[str, Any] | None:
        data = await self.redis.hgetall(job_key(job_id))
        return _decode_job(data) if data else None

    async def update(self, job_id: str, status: str, **values: Any) -> None:
        mapping: dict[str, str] = {"status": status, "updated_at": utcnow()}
        for field, value in values.items():
            mapping[field] = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value or "")
        await self.redis.hset(job_key(job_id), mapping=mapping)

    async def enqueue_approval(self, job_id: str, approved: bool) -> str:
        key = job_key(job_id)
        # WATCH evita que dos usuarios despachen el mismo checkpoint dos veces.
        for _ in range(5):
            try:
                async with self.redis.pipeline(transaction=True) as pipe:
                    await pipe.watch(key)
                    current = await pipe.hgetall(key)
                    if not current:
                        return "NOT_FOUND"
                    if current.get("status") != "WAITING_APPROVAL":
                        return "NOT_WAITING"
                    pipe.multi()
                    pipe.hset(key, mapping={"status": "QUEUED_RESUME", "updated_at": utcnow(),
                                            "approval_decision": "approved" if approved else "rejected"})
                    pipe.xadd(self.config.stream_name, {"job_id": job_id, "kind": "resume"})
                    await pipe.execute()
                    return "QUEUED"
            except WatchError:
                continue
        return "CONFLICT"

    async def ensure_group(self) -> None:
        try:
            await self.redis.xgroup_create(self.config.stream_name, self.config.worker_group,
                                           id="0", mkstream=True)
        except Exception as exc:
            # BUSYGROUP indica que el grupo ya existe; cualquier otro error debe propagarse.
            if "BUSYGROUP" not in str(exc):
                raise
