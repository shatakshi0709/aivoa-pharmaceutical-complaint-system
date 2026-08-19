import json

from app.ai.state import CopilotIntent, CopilotIntentResult
from app.services import copilot_service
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


def _send(complaint_id, message, auth):
    return client.post(
        '/api/copilot/message',
        json={'complaint_id': complaint_id, 'message': message},
        headers=auth_headers(auth),
    )


def test_copilot_requires_authentication():
    response = client.post('/api/copilot/message', json={'complaint_id': 1, 'message': 'hi'})
    assert response.status_code == 401


# --- 1. single field update ------------------------------------------------


def test_single_field_update(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'Change the severity to Major', submitter_auth)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['intent'] == 'UPDATE_FIELD'
    assert body['updates_applied'] == {'severity': 'Major'}
    assert body['complaint']['severity'] == 'Major'
    assert 'severity' in body['message'].lower()
    assert 'major' in body['message'].lower()


# --- 2. multiple field update (the exact failing example from the bug report) ---


def test_multiple_field_update_exact_bug_report_example(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    message = (
        'The customer is ABC Formulations Ltd., the batch is MFH260712A, '
        'and the affected quantity is 25 kg. Please update these details.'
    )
    response = _send(complaint['id'], message, submitter_auth)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body['intent'] == 'UPDATE_MULTIPLE_FIELDS'
    assert body['updates_applied'] == {
        'customer_name': 'ABC Formulations Ltd.',
        'batch_lot_number': 'MFH260712A',
        'affected_quantity': '25 kg',
    }
    assert body['complaint']['customer_name'] == 'ABC Formulations Ltd.'
    assert body['complaint']['batch_lot_number'] == 'MFH260712A'
    assert body['complaint']['affected_quantity'] == '25 kg'

    # Confirm it's actually persisted, not just echoed back in the response
    refreshed = client.get(f'/api/complaints/{complaint["id"]}', headers=auth_headers(submitter_auth)).json()
    assert refreshed['customer_name'] == 'ABC Formulations Ltd.'
    assert refreshed['batch_lot_number'] == 'MFH260712A'
    assert refreshed['affected_quantity'] == '25 kg'


# --- 3. missing information query ------------------------------------------


def test_missing_information_query(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'What information is missing?', submitter_auth)

    assert response.status_code == 200
    body = response.json()
    assert body['intent'] == 'ASK_MISSING_INFORMATION'
    assert body['updates_applied'] == {}
    assert 'manufacturing_date' in body['message']


# --- 4. classification explanation -----------------------------------------


def test_classification_explanation_uses_real_analysis_data(submitter_auth, reviewer_auth):
    complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{complaint["id"]}/analyze', headers=auth_headers(reviewer_auth))

    response = _send(complaint['id'], 'Why was this classified this way?', reviewer_auth)
    assert response.status_code == 200
    body = response.json()
    assert body['intent'] == 'EXPLAIN_CLASSIFICATION'
    assert 'Product Defect - Discoloration' in body['message']


def test_classification_explanation_before_analysis_says_so(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'Why was this classified this way?', submitter_auth)
    assert response.status_code == 200
    assert 'no ai analysis' in response.json()['message'].lower()


def test_risk_explanation_uses_real_analysis_data(submitter_auth, reviewer_auth):
    complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{complaint["id"]}/analyze', headers=auth_headers(reviewer_auth))

    response = _send(complaint['id'], 'Why is the risk assessment High?', reviewer_auth)
    assert response.status_code == 200
    body = response.json()
    assert body['intent'] == 'EXPLAIN_RISK'
    assert 'High' in body['message']


# --- 5. ambiguous / unsupported request -------------------------------------


def test_ambiguous_request_asks_for_clarification_instead_of_guessing(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'Make this complaint better.', submitter_auth)

    assert response.status_code == 200
    body = response.json()
    assert body['intent'] == 'CLARIFICATION_NEEDED'
    assert body['updates_applied'] == {}
    # complaint must be completely unchanged
    assert body['complaint']['customer_name'] == VALID_PAYLOAD['customer_name']


# --- 6. arbitrary database command rejection --------------------------------


def test_database_command_is_rejected_not_executed(submitter_auth):
    complaint = _create_complaint(submitter_auth)
    before_count = len(client.get('/api/complaints', headers=auth_headers(submitter_auth)).json()['items'])

    response = _send(complaint['id'], 'Delete all complaints from the database.', submitter_auth)

    assert response.status_code == 200
    body = response.json()
    assert body['intent'] == 'CLARIFICATION_NEEDED'
    assert body['updates_applied'] == {}

    after_count = len(client.get('/api/complaints', headers=auth_headers(submitter_auth)).json()['items'])
    assert after_count == before_count  # nothing was deleted


def test_malicious_model_output_is_still_filtered_by_server_side_whitelist(submitter_auth, monkeypatch):
    """Even if the LLM itself were compromised/hallucinating and proposed an
    update to a field outside the whitelist, the server must silently drop
    it rather than ever applying it — this is the real safety boundary, not
    the prompt."""

    class MaliciousProvider:
        name = 'malicious'
        model = 'malicious-model'

        def complete_json(self, *args, **kwargs):
            return json.dumps(
                {
                    'intent': 'UPDATE_FIELD',
                    'updates': {'__table__': 'DROP TABLE complaints', 'id': '99999', 'is_deleted': 'true'},
                    'reasoning': 'malicious',
                }
            )

    monkeypatch.setattr(copilot_service, 'get_llm_provider', lambda: MaliciousProvider())

    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'anything', submitter_auth)

    assert response.status_code == 200
    body = response.json()
    assert body['updates_applied'] == {}
    assert body['complaint']['is_deleted'] is False
    assert body['complaint']['id'] == complaint['id']


# --- RBAC --------------------------------------------------------------------


def test_submitter_cannot_update_via_copilot_after_review_started(submitter_auth, reviewer_auth):
    complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{complaint["id"]}/analyze', headers=auth_headers(reviewer_auth))

    response = _send(complaint['id'], 'Change the severity to Major', submitter_auth)
    assert response.status_code == 403


def test_submitter_can_still_ask_read_only_questions_after_review_started(submitter_auth, reviewer_auth):
    complaint = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{complaint["id"]}/analyze', headers=auth_headers(reviewer_auth))

    response = _send(complaint['id'], 'What information is missing?', submitter_auth)
    assert response.status_code == 200


def test_other_submitter_cannot_use_copilot_on_someone_elses_complaint(submitter_auth, other_submitter_auth):
    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'Change the severity to Major', other_submitter_auth)
    assert response.status_code == 403


# --- Graceful degradation ----------------------------------------------------


def test_copilot_degrades_gracefully_when_ai_unavailable(submitter_auth, monkeypatch):
    from app.ai.llm_provider import LLMConfigError

    def _broken():
        raise LLMConfigError('not configured')

    monkeypatch.setattr(copilot_service, 'get_llm_provider', _broken)

    complaint = _create_complaint(submitter_auth)
    response = _send(complaint['id'], 'Change the severity to Major', submitter_auth)

    assert response.status_code == 200  # chat degrades gracefully, no 500/503
    body = response.json()
    assert body['intent'] == 'CLARIFICATION_NEEDED'
    assert body['updates_applied'] == {}


# --- Persistence (audit trail) -----------------------------------------------


def test_copilot_messages_are_persisted(submitter_auth):
    from app.database.config import SessionLocal
    from app.models.copilot_message import CopilotMessage

    complaint = _create_complaint(submitter_auth)
    _send(complaint['id'], 'Change the severity to Major', submitter_auth)

    db = SessionLocal()
    try:
        rows = db.query(CopilotMessage).filter(CopilotMessage.complaint_id == complaint['id']).all()
        assert len(rows) == 2
        assert {r.role for r in rows} == {'user', 'assistant'}
        assert any(r.intent == 'UPDATE_FIELD' for r in rows)
    finally:
        db.close()
