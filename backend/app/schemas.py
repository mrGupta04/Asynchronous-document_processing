from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import JobStatus


class JobRead(BaseModel):
    id: UUID
    celery_task_id: str | None = None
    status: JobStatus
    stage: str
    progress: int
    attempt: int
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class DocumentRead(BaseModel):
    id: UUID
    filename: str
    content_type: str | None = None
    file_size: int
    status: JobStatus
    title: str | None = None
    category: str | None = None
    summary: str | None = None
    extracted_output: dict[str, Any] | None = None
    reviewed_output: dict[str, Any] | None = None
    final_output: dict[str, Any] | None = None
    is_finalized: bool
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime
    finalized_at: datetime | None = None
    latest_job: JobRead | None = None
    jobs: list[JobRead] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]
    total: int


class ReviewUpdateRequest(BaseModel):
    reviewed_output: dict[str, Any]


class ProgressEvent(BaseModel):
    event_type: str
    document_id: UUID
    job_id: UUID
    status: JobStatus
    stage: str
    progress: int
    attempt: int
    error_message: str | None = None
    timestamp: datetime
