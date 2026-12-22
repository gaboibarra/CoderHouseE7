"""Contratos HTTP tipados y validados por Pydantic."""
from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

Action = Literal["analyze", "publish_report"]
JobStatus = Literal[
    "PENDING", "RUNNING", "WAITING_APPROVAL", "QUEUED_RESUME",
    "DONE", "FAILED", "REJECTED",
]


class TaskCreate(BaseModel):
    question: str = Field(min_length=10, max_length=2000,
                          description="Investigación técnica a realizar.")
    action: Action = Field(default="analyze", description="La operación publish_report es crítica.")
    batch_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Agrupa corridas para LangSmith.")


class TaskCreated(BaseModel):
    job_id: str
    status: JobStatus
    status_url: str


class ApprovalRequest(BaseModel):
    approved: bool


class TaskRecord(BaseModel):
    job_id: str
    question: str
    action: Action
    batch_id: str | None = None
    status: JobStatus
    created_at: str
    updated_at: str
    result: str | None = None
    error: str | None = None
    approval_requested: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    route_history: list[str] | None = None
    publication_status: str | None = None


class HealthResponse(BaseModel):
    status: str
    redis: str
