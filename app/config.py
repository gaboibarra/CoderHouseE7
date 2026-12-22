"""Configuración de FastAPI/worker. No se cargan secretos desde el repositorio."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class AppConfig:
    redis_url: str = field(default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0"))
    stream_name: str = field(default_factory=lambda: os.getenv("JOBS_STREAM", "e7:jobs"))
    worker_group: str = field(default_factory=lambda: os.getenv("WORKER_GROUP", "e7-workers"))
    worker_concurrency: int = field(default_factory=lambda: int(os.getenv("WORKER_CONCURRENCY", "5")))
    approval_key: str = field(default_factory=lambda: os.getenv("ADMIN_APPROVAL_KEY", ""))
    claim_idle_ms: int = field(default_factory=lambda: int(os.getenv("CLAIM_IDLE_MS", "60000")))

    def validate(self, *, require_approval_key: bool = True) -> None:
        if require_approval_key and (not self.approval_key or self.approval_key.startswith("REEMPLAZAR")):
            raise ValueError("Configurá ADMIN_APPROVAL_KEY en .env antes de iniciar FastAPI.")
        if self.worker_concurrency < 1 or self.worker_concurrency > 20:
            raise ValueError("WORKER_CONCURRENCY debe estar entre 1 y 20.")
        if self.claim_idle_ms < 10000:
            raise ValueError("CLAIM_IDLE_MS debe ser >= 10000 ms.")
