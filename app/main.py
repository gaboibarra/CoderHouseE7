"""FastAPI: solicitud no bloqueante, polling y aprobación externa segura."""
from __future__ import annotations

import secrets
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException, Request, status
from redis.asyncio import Redis

from app.config import AppConfig
from app.jobs import JobStore
from app.schemas import ApprovalRequest, HealthResponse, TaskCreate, TaskCreated, TaskRecord


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = AppConfig()
    cfg.validate()
    redis = Redis.from_url(cfg.redis_url, decode_responses=True)
    await redis.ping()
    app.state.store = JobStore(redis, cfg)
    app.state.redis = redis
    app.state.cfg = cfg
    try:
        yield
    finally:
        await redis.aclose()


app = FastAPI(
    title="CoderHouse E7 — API de Orquestador Multiagente",
    description="Cola Redis Streams, checkpoints de LangGraph, LangSmith y HITL.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse)
async def health(request: Request):
    await request.app.state.redis.ping()
    return {"status": "ok", "redis": "connected"}


@app.post("/tasks", response_model=TaskCreated, status_code=status.HTTP_202_ACCEPTED)
async def submit_task(task: TaskCreate, request: Request):
    # No se ejecutan agentes ni llamadas a LLM dentro de la petición HTTP.
    item = await request.app.state.store.submit(task.question, task.action, task.batch_id)
    return {**item, "status_url": f"/tasks/{item['job_id']}"}


@app.get("/tasks/{job_id}", response_model=TaskRecord)
async def get_task(job_id: str, request: Request):
    row = await request.app.state.store.get(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Trabajo no encontrado")
    return row


@app.post("/tasks/{job_id}/approve", status_code=status.HTTP_202_ACCEPTED)
async def approve_task(job_id: str, payload: ApprovalRequest, request: Request,
                       x_approval_key: str | None = Header(default=None)):
    expected = request.app.state.cfg.approval_key
    if not x_approval_key or not secrets.compare_digest(expected, x_approval_key):
        raise HTTPException(status_code=403, detail="Clave de aprobación inválida")
    result = await request.app.state.store.enqueue_approval(job_id, payload.approved)
    if result == "NOT_FOUND":
        raise HTTPException(status_code=404, detail="Trabajo no encontrado")
    if result != "QUEUED":
        raise HTTPException(status_code=409, detail="El trabajo no está esperando una aprobación")
    return {"job_id": job_id, "status": "QUEUED_RESUME", "approved": payload.approved}
