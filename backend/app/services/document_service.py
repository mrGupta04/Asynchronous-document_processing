from __future__ import annotations

import csv
import io
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import Document, JobStatus, ProcessingJob

SORT_FIELDS = {"created_at", "updated_at", "filename", "status", "title", "category"}
SORT_ORDERS = {"asc", "desc"}


def _sanitize_filename(filename: str) -> str:
    return Path(filename).name.replace(" ", "_")


async def create_documents_with_jobs(db: Session, files: list[UploadFile]) -> list[Document]:
    from app.tasks import process_document_task

    settings.storage_dir.mkdir(parents=True, exist_ok=True)

    created_pairs: list[tuple[UUID, UUID]] = []
    created_doc_ids: list[UUID] = []

    for file in files:
        if not file.filename:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Filename is required.")

        sanitized_name = _sanitize_filename(file.filename)
        document = Document(
            filename=sanitized_name,
            content_type=file.content_type,
            file_size=0,
            storage_path="",
            status=JobStatus.queued,
        )
        db.add(document)
        db.flush()

        storage_name = f"{document.id}_{sanitized_name}"
        storage_path = settings.storage_dir / storage_name
        file_size = 0
        with storage_path.open("wb") as destination:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                destination.write(chunk)
                file_size += len(chunk)
        await file.close()

        document.storage_path = str(storage_path)
        document.file_size = file_size

        job = ProcessingJob(
            document_id=document.id,
            status=JobStatus.queued,
            stage="job_queued",
            progress=0,
            attempt=1,
        )
        db.add(job)
        db.flush()

        created_pairs.append((document.id, job.id))
        created_doc_ids.append(document.id)

    db.commit()

    for document_id, job_id in created_pairs:
        job = db.get(ProcessingJob, job_id)
        document = db.get(Document, document_id)
        if job is None or document is None:
            continue

        try:
            result = process_document_task.delay(str(document_id), str(job_id))
            job.celery_task_id = result.id
        except Exception as exc:  # noqa: BLE001
            job.status = JobStatus.failed
            job.stage = "job_failed"
            job.error_message = f"Failed to dispatch Celery job: {exc}"
            document.status = JobStatus.failed
            document.error_message = job.error_message

        db.add(job)
        db.add(document)
    db.commit()

    documents = (
        db.query(Document)
        .options(selectinload(Document.jobs))
        .filter(Document.id.in_(created_doc_ids))
        .order_by(Document.created_at.desc())
        .all()
    )
    return documents


def list_documents(
    db: Session,
    *,
    search: str | None,
    status_filter: JobStatus | None,
    sort_by: str,
    sort_order: str,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    sort_field = sort_by if sort_by in SORT_FIELDS else "created_at"
    order = sort_order if sort_order in SORT_ORDERS else "desc"

    query = db.query(Document).options(selectinload(Document.jobs))

    if search:
        search_pattern = f"%{search}%"
        query = query.filter(
            or_(
                Document.filename.ilike(search_pattern),
                Document.title.ilike(search_pattern),
                Document.category.ilike(search_pattern),
                Document.summary.ilike(search_pattern),
            )
        )

    if status_filter:
        query = query.filter(Document.status == status_filter)

    column = getattr(Document, sort_field)
    if order == "asc":
        query = query.order_by(column.asc())
    else:
        query = query.order_by(column.desc())

    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return items, total


def get_document_or_404(db: Session, document_id: UUID) -> Document:
    document = (
        db.query(Document)
        .options(selectinload(Document.jobs))
        .filter(Document.id == document_id)
        .first()
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return document


def get_job_or_404(db: Session, job_id: UUID) -> ProcessingJob:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return job


def retry_document_job(db: Session, document_id: UUID) -> ProcessingJob:
    from app.tasks import process_document_task

    document = get_document_or_404(db, document_id)

    latest_job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.document_id == document_id)
        .order_by(ProcessingJob.attempt.desc(), ProcessingJob.created_at.desc())
        .first()
    )
    if latest_job is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No existing job to retry.")
    if latest_job.status != JobStatus.failed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only failed jobs can be retried.",
        )

    retry_job = ProcessingJob(
        document_id=document_id,
        status=JobStatus.queued,
        stage="job_queued",
        progress=0,
        attempt=latest_job.attempt + 1,
    )
    document.status = JobStatus.queued
    document.error_message = None

    db.add(retry_job)
    db.add(document)
    db.commit()
    db.refresh(retry_job)

    try:
        result = process_document_task.delay(str(document_id), str(retry_job.id))
        retry_job.celery_task_id = result.id
    except Exception as exc:  # noqa: BLE001
        retry_job.status = JobStatus.failed
        retry_job.stage = "job_failed"
        retry_job.error_message = f"Failed to dispatch Celery retry job: {exc}"
        document.status = JobStatus.failed
        document.error_message = retry_job.error_message
        db.add(document)

    db.add(retry_job)
    db.commit()
    db.refresh(retry_job)
    return retry_job


def update_reviewed_output(db: Session, document_id: UUID, reviewed_output: dict) -> Document:
    document = get_document_or_404(db, document_id)
    if not document.extracted_output and not document.reviewed_output:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document has no extracted output to review.",
        )

    document.reviewed_output = reviewed_output
    document.title = str(reviewed_output.get("title", document.title or "")) or None
    document.category = str(reviewed_output.get("category", document.category or "")) or None
    document.summary = str(reviewed_output.get("summary", document.summary or "")) or None
    db.add(document)
    db.commit()
    db.refresh(document)
    return get_document_or_404(db, document_id)


def finalize_document(db: Session, document_id: UUID) -> Document:
    document = get_document_or_404(db, document_id)
    output = document.reviewed_output or document.extracted_output
    if output is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot finalize without extracted/reviewed output.",
        )

    document.is_finalized = True
    document.final_output = output
    document.finalized_at = datetime.now(UTC)
    db.add(document)
    db.commit()
    db.refresh(document)
    return get_document_or_404(db, document_id)


def get_finalized_documents(db: Session) -> list[Document]:
    return (
        db.query(Document)
        .filter(Document.is_finalized.is_(True))
        .order_by(Document.finalized_at.desc().nullslast(), Document.created_at.desc())
        .all()
    )


def build_export_records(documents: list[Document]) -> list[dict]:
    records: list[dict] = []
    for document in documents:
        output = document.final_output or {}
        record = {
            "document_id": str(document.id),
            "filename": document.filename,
            "content_type": document.content_type,
            "file_size": document.file_size,
            "title": output.get("title", document.title),
            "category": output.get("category", document.category),
            "summary": output.get("summary", document.summary),
            "extracted_keywords": output.get("extracted_keywords", []),
            "status": output.get("status", document.status.value),
            "finalized_at": document.finalized_at.isoformat() if document.finalized_at else None,
            "final_output": output,
        }
        records.append(record)
    return records


def build_csv_export(records: list[dict]) -> str:
    output_stream = io.StringIO()
    writer = csv.DictWriter(
        output_stream,
        fieldnames=[
            "document_id",
            "filename",
            "content_type",
            "file_size",
            "title",
            "category",
            "summary",
            "extracted_keywords",
            "status",
            "finalized_at",
        ],
    )
    writer.writeheader()
    for record in records:
        row = dict(record)
        keywords = row.get("extracted_keywords", [])
        row["extracted_keywords"] = ", ".join(keywords) if isinstance(keywords, list) else str(keywords)
        row.pop("final_output", None)
        writer.writerow(row)
    return output_stream.getvalue()


def guess_category(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    mapping = {
        ".pdf": "report",
        ".txt": "text",
        ".md": "notes",
        ".doc": "document",
        ".docx": "document",
        ".csv": "spreadsheet",
        ".json": "data",
    }
    return mapping.get(suffix, "general")


def extract_keywords(text: str, limit: int = 8) -> list[str]:
    tokens = re.findall(r"[A-Za-z0-9]{4,}", text.lower())
    counts = Counter(tokens)
    return [keyword for keyword, _ in counts.most_common(limit)]
