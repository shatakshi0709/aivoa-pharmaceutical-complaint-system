import uuid
from pathlib import Path

import pypdfium2 as pdfium
import pytesseract
from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.audit_event import AuditEventType
from app.models.complaint import Complaint
from app.models.document import Document, DocumentStatus
from app.models.user import User
from app.services.audit_service import log_audit_event

settings = get_settings()

PDF_MAGIC_BYTES = b'%PDF-'
MAX_EXTRACTED_TEXT_CHARS = 200_000
OCR_MAX_PAGES = 20
OCR_RENDER_SCALE = 2


class UploadValidationError(Exception):
    """Raised when an uploaded file fails PDF/type/size validation."""


def _upload_root() -> Path:
    root = Path(settings.upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def validate_pdf_content(original_filename: str, content_type: str, content: bytes) -> None:
    if not original_filename.lower().endswith('.pdf'):
        raise UploadValidationError('Only .pdf files are accepted')
    if content_type != 'application/pdf':
        raise UploadValidationError('Only application/pdf content is accepted')
    if not content:
        raise UploadValidationError('Uploaded file is empty')

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise UploadValidationError(f'File exceeds the {settings.max_upload_size_mb}MB size limit')

    # Trust the actual bytes, not just the filename/header: a real PDF starts
    # with the %PDF- magic number regardless of what it was renamed to.
    if not content.startswith(PDF_MAGIC_BYTES):
        raise UploadValidationError('File content is not a valid PDF')


def build_storage_path(complaint_id: int, stored_filename: str) -> Path:
    root = _upload_root()
    # complaint_id is an int path param (never user-controlled text) and
    # stored_filename is always a freshly generated uuid4().hex, so neither
    # can smuggle path-traversal segments — resolve() + is_relative_to() is
    # a defense-in-depth check on top of that.
    candidate = (root / str(complaint_id) / stored_filename).resolve()
    if not candidate.is_relative_to(root):
        raise UploadValidationError('Resolved storage path is outside the upload root')
    return candidate


def generate_stored_filename() -> str:
    return f'{uuid.uuid4().hex}.pdf'


def save_document_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _ocr_pdf_text(path: Path) -> tuple[str | None, str | None]:
    """OCR fallback for scanned/image-only PDFs where pypdf finds no text
    layer at all. Renders each page to a bitmap with pypdfium2 and runs it
    through Tesseract. Isolated here so a broken/missing OCR engine can never
    take down the upload endpoint — every failure mode returns (None, error)
    instead of raising."""
    try:
        pdf = pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        return None, f'Could not render PDF for OCR: {exc}'

    try:
        page_texts = []
        for index in range(min(len(pdf), OCR_MAX_PAGES)):
            page = pdf[index]
            bitmap = page.render(scale=OCR_RENDER_SCALE)
            image = bitmap.to_pil()
            page_texts.append(pytesseract.image_to_string(image))
    except pytesseract.TesseractNotFoundError as exc:
        return None, f'OCR engine is not available on this server: {exc}'
    except Exception as exc:  # noqa: BLE001 - never let a bad scan crash the upload
        return None, f'OCR processing failed: {exc}'
    finally:
        pdf.close()

    text = '\n'.join(page_texts).strip()
    if not text:
        return None, 'OCR did not find any text in the scanned PDF'
    return text[:MAX_EXTRACTED_TEXT_CHARS], None


def extract_pdf_text(path: Path) -> tuple[DocumentStatus, str | None, str | None]:
    """Best-effort text extraction for a text-based PDF. Never raises: any
    failure is reported back as a status + error message so the API stays up."""
    try:
        reader = PdfReader(str(path))
    except (PdfReadError, ValueError, OSError) as exc:
        return DocumentStatus.CORRUPTED, None, f'Could not open PDF: {exc}'
    except Exception as exc:  # noqa: BLE001 - guarantee we never crash on a malformed upload
        return DocumentStatus.CORRUPTED, None, f'Unexpected error opening PDF: {exc}'

    if reader.is_encrypted:
        try:
            result = reader.decrypt('')
        except Exception:  # noqa: BLE001
            result = 0
        if not result:
            return DocumentStatus.PASSWORD_PROTECTED, None, 'PDF is password-protected'

    try:
        pages_text = [page.extract_text() or '' for page in reader.pages]
    except (PdfReadError, ValueError) as exc:
        return DocumentStatus.CORRUPTED, None, f'Could not read PDF pages: {exc}'
    except Exception as exc:  # noqa: BLE001
        return DocumentStatus.EXTRACTION_FAILED, None, f'Unexpected error extracting text: {exc}'

    text = '\n'.join(pages_text).strip()
    if not text:
        # No text layer at all (typical of a scanned/image-only PDF) — fall
        # back to OCR rather than immediately declaring extraction failed.
        ocr_text, ocr_error = _ocr_pdf_text(path)
        if ocr_text:
            return DocumentStatus.TEXT_EXTRACTED, ocr_text, None
        return DocumentStatus.EXTRACTION_FAILED, None, ocr_error or 'No extractable text found in PDF'

    return DocumentStatus.TEXT_EXTRACTED, text[:MAX_EXTRACTED_TEXT_CHARS], None


def create_document_record(
    db: Session,
    complaint: Complaint,
    uploader: User,
    original_filename: str,
    content_type: str,
    content: bytes,
) -> Document:
    validate_pdf_content(original_filename, content_type, content)

    stored_filename = generate_stored_filename()
    storage_path = build_storage_path(complaint.id, stored_filename)
    save_document_file(storage_path, content)

    extraction_status, extracted_text, extraction_error = extract_pdf_text(storage_path)

    document = Document(
        complaint_id=complaint.id,
        uploaded_by_user_id=uploader.id,
        original_filename=Path(original_filename).name,  # strip any path components before storing for display
        stored_filename=stored_filename,
        content_type=content_type,
        file_size=len(content),
        status=extraction_status,
        extracted_text=extracted_text,
        extraction_error=extraction_error,
    )
    db.add(document)
    db.flush()  # assigns document.id, referenced by the audit events below

    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=uploader.id,
        event_type=AuditEventType.DOCUMENT_UPLOADED,
        details={'document_id': document.id, 'filename': document.original_filename, 'file_size': document.file_size},
    )
    log_audit_event(
        db,
        complaint_id=complaint.id,
        actor_user_id=uploader.id,
        event_type=AuditEventType.DOCUMENT_EXTRACTION_COMPLETED,
        # "completed" means the extraction process ran to completion, not
        # that it necessarily succeeded — the outcome is in `status`.
        details={'document_id': document.id, 'status': extraction_status.value},
    )

    db.commit()
    db.refresh(document)
    return document
