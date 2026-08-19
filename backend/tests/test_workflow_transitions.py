"""Tests for the 5-state complaint workflow:
PENDING_TRIAGE -> AI_PROCESSING -> AI_ANALYZED -> READY_TO_COMMIT -> COMMITTED
"""

from app.ai.llm_provider import LLMConfigError
from app.database.config import SessionLocal
from app.models.complaint import Complaint
from app.services import ai_service
from tests.conftest import FakeLLMProvider, auth_headers, client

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


def _db_status(complaint_id: int) -> str:
    db = SessionLocal()
    try:
        return db.query(Complaint).filter(Complaint.id == complaint_id).first().status
    finally:
        db.close()


def test_creation_starts_at_pending_triage(submitter_auth):
    created = _create_complaint(submitter_auth)
    assert created['status'] == 'PENDING_TRIAGE'


def test_ai_processing_is_persisted_before_the_graph_runs(submitter_auth, reviewer_auth, monkeypatch):
    """Requirement: AI_PROCESSING must be committed to the DB *before* the
    (potentially slow) LangGraph execution starts, not set retroactively.
    Verified by having the fake provider itself check the DB mid-call."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    observed_status = {}

    class ObservingProvider(FakeLLMProvider):
        def complete_json(self, system_prompt, user_prompt, *, stage):
            if 'status_at_first_call' not in observed_status:
                observed_status['status_at_first_call'] = _db_status(complaint_id)
            return super().complete_json(system_prompt, user_prompt, stage=stage)

    monkeypatch.setattr(ai_service, 'get_llm_provider', lambda: ObservingProvider())

    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    assert response.status_code == 200, response.text
    assert observed_status['status_at_first_call'] == 'AI_PROCESSING'
    assert response.json()['status'] == 'AI_ANALYZED'


def test_analyze_moves_pending_triage_through_processing_to_analyzed(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    assert created['status'] == 'PENDING_TRIAGE'

    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'AI_ANALYZED'

    refreshed = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['status'] == 'AI_ANALYZED'


def test_failed_analysis_does_not_become_ai_analyzed(submitter_auth, reviewer_auth, monkeypatch):
    def _broken_provider():
        raise LLMConfigError('not configured')

    monkeypatch.setattr(ai_service, 'get_llm_provider', _broken_provider)

    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert response.status_code == 503

    refreshed = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['status'] == 'PENDING_TRIAGE'
    assert refreshed['status'] != 'AI_ANALYZED'
    assert refreshed['status'] != 'AI_PROCESSING'  # must not be left stuck mid-flight


def test_failed_reanalysis_reverts_to_its_prior_status_not_pending_triage(submitter_auth, reviewer_auth, monkeypatch):
    """A failed re-analysis of an already-AI_ANALYZED complaint must revert
    to AI_ANALYZED, not regress all the way back to PENDING_TRIAGE."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    def _broken_provider():
        raise LLMConfigError('not configured')

    monkeypatch.setattr(ai_service, 'get_llm_provider', _broken_provider)
    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert response.status_code == 503

    refreshed = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert refreshed['status'] == 'AI_ANALYZED'


def test_mark_ready_requires_ai_analyzed_status(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    # Still PENDING_TRIAGE — no analysis has run yet
    response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409

    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    ready_response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert ready_response.status_code == 200
    assert ready_response.json()['status'] == 'READY_TO_COMMIT'


def test_mark_ready_twice_is_rejected(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))

    response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409


def test_only_reviewer_or_admin_can_reach_ready_to_commit(submitter_auth, reviewer_auth, admin_auth):
    # SUBMITTER is blocked
    created = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))
    forbidden = client.post(f'/api/complaints/{created["id"]}/mark-ready', headers=auth_headers(submitter_auth))
    assert forbidden.status_code == 403

    # QA_REVIEWER is allowed
    reviewer_complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{reviewer_complaint["id"]}/analyze', headers=auth_headers(reviewer_auth))
    allowed = client.post(f'/api/complaints/{reviewer_complaint["id"]}/mark-ready', headers=auth_headers(reviewer_auth))
    assert allowed.status_code == 200

    # ADMIN is allowed
    admin_complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{admin_complaint["id"]}/analyze', headers=auth_headers(admin_auth))
    admin_allowed = client.post(f'/api/complaints/{admin_complaint["id"]}/mark-ready', headers=auth_headers(admin_auth))
    assert admin_allowed.status_code == 200


def test_ready_to_commit_transitions_to_committed(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert commit_response.status_code == 200
    assert commit_response.json()['db_status'] == 'COMMITTED'


def test_committed_is_terminal_no_analyze_no_commit_no_mark_ready(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    assert client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth)).status_code == 409
    assert client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth)).status_code == 409
    assert client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth)).status_code == 409

    final = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert final['status'] == 'COMMITTED'


def test_commit_rejected_from_every_non_ready_status(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    assert client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth)).status_code == 409  # PENDING_TRIAGE

    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth)).status_code == 409  # AI_ANALYZED


def test_submitter_cannot_analyze_mark_ready_or_commit(submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    assert client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(submitter_auth)).status_code == 403
    assert client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(submitter_auth)).status_code == 403
    assert client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(submitter_auth)).status_code == 403


def test_client_cannot_patch_status_through_any_of_the_five_states(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    for attempted_status in ('AI_PROCESSING', 'AI_ANALYZED', 'READY_TO_COMMIT', 'COMMITTED'):
        response = client.patch(
            f'/api/complaints/{complaint_id}',
            json={'status': attempted_status},
            headers=auth_headers(reviewer_auth),
        )
        assert response.status_code == 200  # request succeeds, but...
        assert response.json()['status'] == 'PENDING_TRIAGE'  # ...status is silently ignored, never applied
