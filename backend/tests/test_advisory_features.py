"""Root Cause Recommendation and Complaint Summary — optional, advisory-only
bonus features (app/services/advisory_service.py). Both must never mutate the
complaint record, never affect the 5-state workflow/QMS ledger/audit trail,
and must honestly report insufficient evidence rather than inventing one."""

from app.services import ai_service, advisory_service
from tests.conftest import auth_headers, client

FULL_PAYLOAD = {
    'source': 'Pharmacy',
    'customer_name': 'Apollo Pharmacy',
    'product_type': 'FDF',
    'product_name': 'Amoxicillin Capsules',
    'product_strength_grade': '500 mg',
    'batch_lot_number': 'AMX240602',
    'affected_quantity': '12 capsules',
    'complaint_description': 'Capsules appeared discolored upon receipt.',
    'severity': 'Major',
}

# No complaint_description — enough to create a valid complaint, but not
# enough substance to ground a root cause.
BARE_PAYLOAD = {
    'source': 'Pharmacy',
    'customer_name': 'Apollo Pharmacy',
    'product_type': 'FDF',
    'product_name': 'Amoxicillin Capsules',
    'product_strength_grade': '500 mg',
    'batch_lot_number': 'AMX240602',
    'affected_quantity': '12 capsules',
}


def _create_complaint(auth, payload=FULL_PAYLOAD):
    response = client.post('/api/complaints', json=payload, headers=auth_headers(auth))
    assert response.status_code == 201, response.text
    return response.json()


# --- Root Cause Recommendation ---------------------------------------------------


def test_root_cause_insufficient_evidence_without_description_or_analysis(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth, BARE_PAYLOAD)
    response = client.post(
        f'/api/complaints/{created["id"]}/root-cause-recommendation', headers=auth_headers(reviewer_auth)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['sufficient_evidence'] is False
    assert body['root_cause'] == ''
    assert 'investigation' in body['rationale'].lower()
    assert body['model_name'] == 'n/a'  # short-circuited before any LLM call


def test_root_cause_recommendation_grounded_in_evidence(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    response = client.post(
        f'/api/complaints/{created["id"]}/root-cause-recommendation', headers=auth_headers(reviewer_auth)
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['label'] == 'AI SUGGESTED — Not a final decision'
    assert body['sufficient_evidence'] is True
    assert body['root_cause']
    assert body['model_name'] == 'fake-model'
    assert body['provider'] == 'fake-provider'


def test_root_cause_recommendation_never_modifies_the_complaint(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    before = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()

    client.post(f'/api/complaints/{created["id"]}/root-cause-recommendation', headers=auth_headers(reviewer_auth))

    after = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()
    assert after == before  # no field, and no status transition, changed


def test_submitter_cannot_request_root_cause_recommendation(submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.post(
        f'/api/complaints/{created["id"]}/root-cause-recommendation', headers=auth_headers(submitter_auth)
    )
    assert response.status_code == 403


def test_root_cause_recommendation_returns_controlled_error_when_provider_unavailable(
    submitter_auth, reviewer_auth, monkeypatch
):
    from app.ai.llm_provider import LLMConfigError

    def _broken_provider():
        raise LLMConfigError('super-secret-value-should-not-leak')

    monkeypatch.setattr(advisory_service, 'get_llm_provider', _broken_provider)
    created = _create_complaint(submitter_auth)

    response = client.post(
        f'/api/complaints/{created["id"]}/root-cause-recommendation', headers=auth_headers(reviewer_auth)
    )
    assert response.status_code == 503
    assert 'super-secret-value-should-not-leak' not in response.text


# --- Complaint Summary ------------------------------------------------------------


def test_complaint_summary_grounded_in_evidence(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/summary', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['label'] == 'AI-generated — advisory only'
    assert body['sufficient_evidence'] is True
    assert body['summary']
    assert body['model_name'] == 'fake-model'


def test_complaint_summary_covers_identifiers_even_without_free_text_description(submitter_auth, reviewer_auth):
    """Customer/product/batch are mandatory fields, so a summary is still
    meaningful even when the optional free-text description is blank."""
    created = _create_complaint(submitter_auth, BARE_PAYLOAD)
    response = client.post(f'/api/complaints/{created["id"]}/summary', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200, response.text
    assert response.json()['summary']


def test_complaint_summary_never_modifies_the_complaint(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    before = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()

    client.post(f'/api/complaints/{created["id"]}/summary', headers=auth_headers(reviewer_auth))

    after = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(reviewer_auth)).json()
    assert after == before


def test_submitter_cannot_request_complaint_summary(submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.post(f'/api/complaints/{created["id"]}/summary', headers=auth_headers(submitter_auth))
    assert response.status_code == 403


# --- Full workflow remains unaffected ---------------------------------------------


def test_full_workflow_unaffected_by_advisory_endpoints(submitter_auth, reviewer_auth):
    """create -> analyze -> root-cause/summary (advisory) -> mark-ready ->
    commit -> ledger/audit all still work exactly as before."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    analyze = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert analyze.status_code == 200

    client.post(f'/api/complaints/{complaint_id}/root-cause-recommendation', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/summary', headers=auth_headers(reviewer_auth))

    ready = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert ready.status_code == 200
    assert ready.json()['status'] == 'READY_TO_COMMIT'

    commit = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert commit.status_code == 200
    assert commit.json()['db_status'] == 'COMMITTED'

    ledger = client.get(f'/api/complaints/{complaint_id}/ledger', headers=auth_headers(reviewer_auth))
    assert ledger.status_code == 200
    assert ledger.json()['ledger_reference']

    audit = client.get(f'/api/complaints/{complaint_id}/audit', headers=auth_headers(reviewer_auth))
    audit_event_types = {item['event_type'] for item in audit.json()['items']}
    # The advisory calls above must not have logged anything into the audit trail
    assert audit_event_types <= {
        'COMPLAINT_CREATED',
        'AI_PROCESSING_STARTED',
        'AI_ANALYSIS_COMPLETED',
        'READY_FOR_COMMIT',
        'QMS_COMMITTED',
    }
