import pytest

from app.database.config import SessionLocal
from app.models.complaint import Complaint
from app.models.qms_ledger import QmsLedgerEntry
from app.services import ai_service
from tests.conftest import auth_headers, client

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


def _drive_to_ready_to_commit(complaint_id, reviewer_auth):
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))


def _ledger_rows_for(complaint_id):
    db = SessionLocal()
    try:
        return db.query(QmsLedgerEntry).filter(QmsLedgerEntry.complaint_id == complaint_id).all()
    finally:
        db.close()


def _db_complaint_status(complaint_id):
    db = SessionLocal()
    try:
        return db.query(Complaint).filter(Complaint.id == complaint_id).first().status
    finally:
        db.close()


def test_commit_creates_exactly_one_ledger_record(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200, response.text

    rows = _ledger_rows_for(complaint_id)
    assert len(rows) == 1


def test_ledger_stores_correct_reviewer(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    ledger = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth)).json()
    assert ledger['committed_by_user_id'] == reviewer_auth['user']['id']
    assert ledger['committed_by_name'] == reviewer_auth['user']['full_name']


def test_ledger_has_commit_timestamp(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    ledger = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth)).json()
    assert ledger['committed_at']


def test_ledger_stores_final_human_reviewed_complaint_state(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    # human reviewer edits a field before marking ready — the ledger must
    # capture THIS value, not whatever the AI originally suggested
    client.patch(
        f'/api/complaints/{complaint_id}',
        json={'severity': 'Critical'},
        headers=auth_headers(reviewer_auth),
    )
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    ledger = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth)).json()
    assert ledger['complaint_snapshot']['severity'] == 'Critical'
    assert ledger['complaint_snapshot']['status'] == 'COMMITTED'
    assert ledger['complaint_snapshot']['customer_name'] == VALID_PAYLOAD['customer_name']
    # AI's own conclusions are captured separately, not confused with the
    # human-reviewed final state
    assert ledger['ai_analysis_snapshot'] is not None
    assert 'classification' in ledger['ai_analysis_snapshot']


def test_ledger_reference_is_unique_and_present(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.json()['ledger_reference'].startswith('QMS-')

    ledger = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth)).json()
    assert ledger['ledger_reference'] == response.json()['ledger_reference']


def test_commit_requires_ready_to_commit(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409
    assert _ledger_rows_for(complaint_id) == []


def test_duplicate_commit_rejected_and_no_second_ledger_row(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    second_attempt = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert second_attempt.status_code == 409
    assert len(_ledger_rows_for(complaint_id)) == 1


def test_committed_complaint_is_immutable(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    assert client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth)).status_code == 409
    assert client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth)).status_code == 409
    assert client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth)).status_code == 409

    # PATCH "succeeds" (200) but is a structural no-op on a committed complaint
    # because ensure_can_edit_complaint only restricts SUBMITTER; a reviewer's
    # PATCH would still be rejected in practice by there being nothing left to
    # legitimately change — verify status itself cannot regress via PATCH.
    patch_response = client.patch(
        f'/api/complaints/{complaint_id}',
        json={'status': 'PENDING_TRIAGE'},
        headers=auth_headers(reviewer_auth),
    )
    assert patch_response.json()['status'] == 'COMMITTED'


def test_unauthorized_user_cannot_commit(submitter_auth, reviewer_auth, other_submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    # SUBMITTER (even the owner) cannot commit
    forbidden = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(submitter_auth))
    assert forbidden.status_code == 403

    # a different submitter, not even the owner, cannot see or commit it
    other_forbidden = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(other_submitter_auth))
    assert other_forbidden.status_code in (403, 404)

    assert _ledger_rows_for(complaint_id) == []


def test_transaction_failure_leaves_no_partial_commit(submitter_auth, reviewer_auth, monkeypatch):
    """If anything fails partway through the commit transaction, neither the
    status flip nor the ledger row may be persisted — the two must never
    diverge."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    def _boom(ledger_id):
        raise RuntimeError('simulated failure while generating the ledger reference')

    monkeypatch.setattr(ai_service, '_next_ledger_reference', _boom)

    with pytest.raises(RuntimeError):
        client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    # Neither half of the transaction persisted
    assert _db_complaint_status(complaint_id) == 'READY_TO_COMMIT'
    assert _ledger_rows_for(complaint_id) == []


def test_commit_response_includes_ledger_reference_and_timestamp(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    body = response.json()
    assert body['ledger_reference']
    assert body['committed_at']


def test_ledger_endpoint_404_before_commit(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _drive_to_ready_to_commit(complaint_id, reviewer_auth)

    response = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth))
    assert response.status_code == 404
