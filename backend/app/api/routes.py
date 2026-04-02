from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import JobStatus
from app.schemas import DocumentListResponse, DocumentRead, JobRead, ReviewUpdateRequest
from app.services.document_service import (
    build_csv_export,
    build_export_records,
    create_documents_with_jobs,
    finalize_document,
    get_document_or_404,
    get_finalized_documents,
    get_job_or_404,
    list_documents,
    retry_document_job,
    update_reviewed_output,
)

router = APIRouter()


@router.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@router.post(
    "/documents/upload",
    response_model=list[DocumentRead],
    status_code=status.HTTP_201_CREATED,
)
async def upload_documents(
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
) -> list[DocumentRead]:
    documents = await create_documents_with_jobs(db, files)
    return [DocumentRead.model_validate(document) for document in documents]


@router.get("/documents", response_model=DocumentListResponse)
def fetch_documents(
    search: str | None = Query(default=None),
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    sort_by: Literal["created_at", "updated_at", "filename", "status", "title", "category"] = Query(
        default="created_at"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    items, total = list_documents(
        db,
        search=search,
        status_filter=status_filter,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(items=[DocumentRead.model_validate(item) for item in items], total=total)


@router.get("/documents/{document_id}", response_model=DocumentRead)
def fetch_document_detail(document_id: UUID, db: Session = Depends(get_db)) -> DocumentRead:
    document = get_document_or_404(db, document_id)
    return DocumentRead.model_validate(document)


@router.get("/jobs/{job_id}/progress", response_model=JobRead)
def fetch_job_progress(job_id: UUID, db: Session = Depends(get_db)) -> JobRead:
    job = get_job_or_404(db, job_id)
    return JobRead.model_validate(job)


@router.post("/documents/{document_id}/retry", response_model=JobRead)
def retry_job(document_id: UUID, db: Session = Depends(get_db)) -> JobRead:
    retry_job_record = retry_document_job(db, document_id)
    return JobRead.model_validate(retry_job_record)


@router.patch("/documents/{document_id}/review", response_model=DocumentRead)
def update_review(
    document_id: UUID,
    payload: ReviewUpdateRequest,
    db: Session = Depends(get_db),
) -> DocumentRead:
    updated = update_reviewed_output(db, document_id, payload.reviewed_output)
    return DocumentRead.model_validate(updated)


@router.post("/documents/{document_id}/finalize", response_model=DocumentRead)
def finalize(document_id: UUID, db: Session = Depends(get_db)) -> DocumentRead:
    finalized = finalize_document(db, document_id)
    return DocumentRead.model_validate(finalized)


@router.get("/exports/finalized.json")
def export_finalized_json(db: Session = Depends(get_db)) -> JSONResponse:
    documents = get_finalized_documents(db)
    records = build_export_records(documents)
    return JSONResponse(
        content=records,
        headers={"Content-Disposition": 'attachment; filename="finalized_records.json"'},
    )


@router.get("/exports/finalized.csv")
def export_finalized_csv(db: Session = Depends(get_db)) -> StreamingResponse:
    documents = get_finalized_documents(db)
    records = build_export_records(documents)
    csv_content = build_csv_export(records)
    response = StreamingResponse(iter([csv_content]), media_type="text/csv")
    response.headers["Content-Disposition"] = 'attachment; filename="finalized_records.csv"'
    return response
