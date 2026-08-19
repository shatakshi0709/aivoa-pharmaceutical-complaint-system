from pathlib import Path

import pytesseract

from app.core.config import get_settings
from app.services import document_service
from tests.conftest import auth_headers, client

FIXTURES = Path(__file__).parent / 'fixtures'

VALID_PAYLOAD = {
    'source': 'Pharmacy',
    'customer_name': 'Apollo Pharmacy',
    'product_type': 'FDF',
    'product_name': 'Amoxicillin Capsules',
    'product_strength_grade': '500 mg',
    'batch_lot_number': 'AMX240602',
    'affected_quantity': '12 capsules',
}


def _create_complaint(auth):
    response = client.post('/api/complaints', json=VALID_PAYLOAD, headers=auth_headers(auth))
    assert response.status_code == 201, response.text
    return response.json()


def _upload(complaint_id, auth, filename, content, content_type='application/pdf'):
    return client.post(
        f'/api/uploads/complaint/{complaint_id}',
        files={'file': (filename, content, content_type)},
        headers=auth_headers(auth),
    )


def test_upload_requires_authentication():
    response = client.post(
        '/api/uploads/complaint/1',
        files={'file': ('x.pdf', b'%PDF-1.4 fake', 'application/pdf')},
    )
    assert response.status_code == 401


def test_upload_valid_pdf_extracts_text(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, 'valid_sample.pdf', content)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['status'] == 'TEXT_EXTRACTED'
    assert 'discolored' in body['extracted_text']
    assert body['complaint_id'] == complaint['id']
    # internal storage filename must never be exposed to clients
    assert 'stored_filename' not in body


def test_upload_rejects_non_pdf_extension(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _upload(complaint['id'], submitter_auth, 'notes.txt', b'just text', content_type='text/plain')
    assert response.status_code == 400


def test_upload_rejects_file_with_pdf_extension_but_wrong_content(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    # Renamed .txt content: filename/content-type claim PDF, actual bytes don't.
    response = _upload(complaint['id'], submitter_auth, 'fake.pdf', b'not really a pdf')
    assert response.status_code == 400
    assert 'not a valid PDF' in response.json()['detail']


def test_upload_rejects_oversized_file(submitter_auth, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'max_upload_size_mb', 1)
    complaint = _create_complaint(submitter_auth)

    oversized = b'%PDF-1.4' + (b'0' * (2 * 1024 * 1024))
    response = _upload(complaint['id'], submitter_auth, 'big.pdf', oversized)
    assert response.status_code == 400
    assert 'size limit' in response.json()['detail']


def test_upload_handles_corrupted_pdf_gracefully(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'corrupted.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, 'corrupted.pdf', content)
    assert response.status_code == 201, response.text
    assert response.json()['status'] == 'CORRUPTED'
    assert response.json()['extracted_text'] is None


def test_upload_handles_password_protected_pdf(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'password_protected.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, 'locked.pdf', content)
    assert response.status_code == 201, response.text
    assert response.json()['status'] == 'PASSWORD_PROTECTED'
    assert response.json()['extracted_text'] is None


def test_upload_filename_path_traversal_is_neutralized(submitter_auth, tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, 'upload_dir', str(tmp_path))
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, '../../etc/passwd.pdf', content)
    assert response.status_code == 201, response.text

    stored_files = list(tmp_path.rglob('*.pdf'))
    assert len(stored_files) == 1
    # Every stored file must resolve to inside the configured upload root.
    assert stored_files[0].resolve().is_relative_to(tmp_path.resolve())
    assert not (tmp_path.parent / 'passwd.pdf').exists()


def test_list_and_get_document(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()
    uploaded = _upload(complaint['id'], submitter_auth, 'valid_sample.pdf', content).json()

    list_response = client.get(f'/api/uploads/complaint/{complaint["id"]}', headers=auth_headers(submitter_auth))
    assert list_response.status_code == 200
    assert len(list_response.json()['items']) == 1

    get_response = client.get(f'/api/uploads/{uploaded["id"]}', headers=auth_headers(submitter_auth))
    assert get_response.status_code == 200
    assert get_response.json()['extracted_text']


def test_other_submitter_cannot_access_documents(submitter_auth, other_submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()
    uploaded = _upload(complaint['id'], submitter_auth, 'valid_sample.pdf', content).json()

    response = client.get(f'/api/uploads/{uploaded["id"]}', headers=auth_headers(other_submitter_auth))
    assert response.status_code == 403

    list_response = client.get(
        f'/api/uploads/complaint/{complaint["id"]}', headers=auth_headers(other_submitter_auth)
    )
    assert list_response.status_code == 403


def test_reviewer_can_access_any_complaint_documents(submitter_auth, reviewer_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()
    uploaded = _upload(complaint['id'], submitter_auth, 'valid_sample.pdf', content).json()

    response = client.get(f'/api/uploads/{uploaded["id"]}', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200


def test_upload_scanned_pdf_falls_back_to_ocr(submitter_auth):
    """A scanned/image-only PDF has no text layer at all, so pypdf's
    extract_text() returns '' — the service should fall back to OCR and
    still recover the text rather than declaring extraction failed."""
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'scanned_with_text.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, 'scanned_with_text.pdf', content)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['status'] == 'TEXT_EXTRACTED'
    assert 'AMX240602' in body['extracted_text']


def test_upload_scanned_blank_pdf_ocr_finds_nothing_gracefully(submitter_auth):
    """A scanned page with no text at all: OCR legitimately finds nothing.
    Must resolve to EXTRACTION_FAILED with a clear message, not a crash."""
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'scanned_blank.pdf').read_bytes()

    response = _upload(complaint['id'], submitter_auth, 'scanned_blank.pdf', content)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['status'] == 'EXTRACTION_FAILED'
    assert body['extracted_text'] is None
    assert 'OCR' in body['extraction_error']


def test_ocr_engine_crash_handled_gracefully(submitter_auth, monkeypatch):
    """If the OCR engine itself blows up mid-page (corrupt render, tesseract
    crash, etc.), the upload must still succeed with a failure status —
    never a 500."""

    def _boom(*args, **kwargs):
        raise RuntimeError('tesseract process crashed')

    monkeypatch.setattr(document_service.pytesseract, 'image_to_string', _boom)

    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'scanned_with_text.pdf').read_bytes()
    response = _upload(complaint['id'], submitter_auth, 'scanned_with_text.pdf', content)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body['status'] == 'EXTRACTION_FAILED'
    assert 'OCR processing failed' in body['extraction_error']


def test_ocr_engine_not_installed_handled_gracefully(submitter_auth, monkeypatch):
    """If Tesseract isn't installed/found on the server at all, uploads must
    still succeed with a descriptive failure status instead of crashing."""

    def _not_found(*args, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(document_service.pytesseract, 'image_to_string', _not_found)

    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'scanned_with_text.pdf').read_bytes()
    response = _upload(complaint['id'], submitter_auth, 'scanned_with_text.pdf', content)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body['status'] == 'EXTRACTION_FAILED'
    assert 'OCR engine is not available' in body['extraction_error']


def test_download_document_returns_pdf_bytes(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()
    uploaded = _upload(complaint['id'], submitter_auth, 'valid_sample.pdf', content).json()

    response = client.get(f'/api/uploads/{uploaded["id"]}/download', headers=auth_headers(submitter_auth))
    assert response.status_code == 200
    assert response.headers['content-type'] == 'application/pdf'
    assert response.content.startswith(b'%PDF-')
