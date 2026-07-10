# app/routers/file.py
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.file import FileObject
from app.models.user import User
from app.schemas.common import Page
from app.schemas.file import FileResponse
from app.services.crud import paginate
from app.services.storage import get_storage

router = APIRouter(prefix="/files", tags=["Files"])

ALLOWED_CONTENT_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
}


def get_file_or_404(file_id: int, db: Session, user: User) -> FileObject:
    file = (
        db.query(FileObject)
        .filter(FileObject.id == file_id, FileObject.company_id == user.company_id)
        .first()
    )
    if not file:
        raise HTTPException(status_code=404, detail="File not found")
    return file


@router.post("/", response_model=FileResponse, status_code=201)
def upload_file(
    file: UploadFile,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Multipart upload (PDF/JPG/PNG). All roles — drivers send PODs from phones."""
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Content type {file.content_type} not allowed "
            "(pdf, jpeg, png only)",
        )
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if file.size is not None and file.size > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {settings.MAX_UPLOAD_MB} MB limit",
        )

    storage = get_storage()
    key = storage.save(current_user.company_id, file.filename or "upload", file.file)
    record = FileObject(
        company_id=current_user.company_id,
        filename=file.filename or "upload",
        content_type=file.content_type,
        size=file.size or 0,
        storage_key=key,
        uploaded_by=current_user.id,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


@router.get("/", response_model=Page[FileResponse])
def list_files(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(FileObject)
        .filter(FileObject.company_id == current_user.company_id)
        .order_by(FileObject.created_at.desc())
    )
    items, total = paginate(query, limit, offset)
    return Page(items=items, total=total, limit=limit, offset=offset)


@router.get("/{file_id}")
def download_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Streams the file back — always company-scoped."""
    record = get_file_or_404(file_id, db, current_user)
    payload = get_storage().read(record.storage_key)
    return Response(
        content=payload,
        media_type=record.content_type,
        headers={"Content-Disposition": f'inline; filename="{record.filename}"'},
    )
