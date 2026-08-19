from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database.session import get_db
from app.models.document import Document
from app.models.user import User, UserRole
from app.schemas.document import DocumentDetail, DocumentRead
from app.services.complaint_service import get_visible_complaint_or_404
from app.services.document_service import UploadValidationError, build_storage_path, create_document_record

router = APIRouter(prefix='/uploads', tags=['Uploads'])


def _get_visible_document(db: Session, document_id: int, current_user: User) -> Document:
    document = db.query(Document).filter(Document.id == document_id).first()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Document not found')
    # Reuses the complaint's own visibility rule: a document is only as
    # visible as the complaint it belongs to.
    get_visible_complaint_or_404(db, document.complaint_id, current_user)
    return document


@router.post('/complaint/{complaint_id}', status_code=status.HTTP_201_CREATED, response_model=DocumentDetail)
async def upload_complaint_document(
    complaint_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    complaint = get_visible_complaint_or_404(db, complaint_id, current_user)

    content = await file.read()
    try:
        document = create_document_record(
            db=db,
            complaint=complaint,
            uploader=current_user,
            original_filename=file.filename or 'upload.pdf',
            content_type=file.content_type or '',
            content=content,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return DocumentDetail.model_validate(document)


@router.get('/complaint/{complaint_id}', response_model=dict)
def list_complaint_documents(
    complaint_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_visible_complaint_or_404(db, complaint_id, current_user)
    documents = (
        db.query(Document)
        .filter(Document.complaint_id == complaint_id)
        .order_by(Document.created_at.desc())
        .all()
    )
    return {'items': [DocumentRead.model_validate(doc).model_dump(mode='json') for doc in documents]}


@router.get('/{document_id}', response_model=DocumentDetail)
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = _get_visible_document(db, document_id, current_user)
    return DocumentDetail.model_validate(document)


@router.get('/{document_id}/download')
def download_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = _get_visible_document(db, document_id, current_user)
    storage_path = build_storage_path(document.complaint_id, document.stored_filename)
    if not storage_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Stored file is missing')

    # FileResponse streams the file by path server-side; the client only
    # ever sees the original filename, never the internal storage path.
    return FileResponse(
        path=storage_path,
        media_type='application/pdf',
        filename=document.original_filename,
    )


@router.delete('/{document_id}', status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = _get_visible_document(db, document_id, current_user)
    if current_user.role == UserRole.SUBMITTER and document.uploaded_by_user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail='You cannot delete this document')

    storage_path = build_storage_path(document.complaint_id, document.stored_filename)
    storage_path.unlink(missing_ok=True)
    db.delete(document)
    db.commit()
    return None
