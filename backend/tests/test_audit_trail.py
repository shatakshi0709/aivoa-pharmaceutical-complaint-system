from pathlib import Path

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


def _audit_events(complaint_id, auth, order='desc'):
    response = client.get(
        f'/api/complaints/{complaint_id}/audit', params={'order': order}, headers=auth_headers(auth)
    )
    assert response.status_code == 200, response.text
    return response.json()['items']


def _event_types(events):
    return [e['event_type'] for e in events]


def test_complaint_creation_creates_audit_event(submitter_auth):
    created = _create_complaint(submitter_auth)
    events = _audit_events(created['id'], submitter_auth)

    assert 'COMPLAINT_CREATED' in _event_types(events)
    creation_event = next(e for e in events if e['event_type'] == 'COMPLAINT_CREATED')
    assert creation_event['actor_user_id'] == submitter_auth['user']['id']
    assert creation_event['actor_name'] == submitter_auth['user']['full_name']
    assert creation_event['details']['complaint_number'] == created['complaint_number']


def test_document_upload_creates_audit_events(submitter_auth):
    created = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()

    upload = client.post(
        f'/api/uploads/complaint/{created["id"]}',
        files={'file': ('valid_sample.pdf', content, 'application/pdf')},
        headers=auth_headers(submitter_auth),
    )
    assert upload.status_code == 201, upload.text

    events = _audit_events(created['id'], submitter_auth)
    types = _event_types(events)
    assert 'DOCUMENT_UPLOADED' in types
    assert 'DOCUMENT_EXTRACTION_COMPLETED' in types

    extraction_event = next(e for e in events if e['event_type'] == 'DOCUMENT_EXTRACTION_COMPLETED')
    assert extraction_event['details']['status'] == 'TEXT_EXTRACTED'


def test_ai_processing_started_and_completed_create_audit_events(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    client.post(f'/api/complaints/{created["id"]}/analyze', headers=auth_headers(reviewer_auth))

    events = _audit_events(created['id'], reviewer_auth)
    types = _event_types(events)
    assert 'AI_PROCESSING_STARTED' in types
    assert 'AI_ANALYSIS_COMPLETED' in types

    completed_event = next(e for e in events if e['event_type'] == 'AI_ANALYSIS_COMPLETED')
    assert completed_event['actor_user_id'] == reviewer_auth['user']['id']
    assert 'classification' in completed_event['details']


def test_normal_field_update_creates_field_updated_event(submitter_auth):
    created = _create_complaint(submitter_auth)
    client.patch(
        f'/api/complaints/{created["id"]}',
        json={'severity': 'Major'},
        headers=auth_headers(submitter_auth),
    )

    events = _audit_events(created['id'], submitter_auth)
    field_updates = [e for e in events if e['event_type'] == 'FIELD_UPDATED']
    assert len(field_updates) == 1
    assert field_updates[0]['details']['fields_changed'] == ['severity']
    assert field_updates[0]['actor_user_id'] == submitter_auth['user']['id']


def test_ai_review_accept_creates_human_review_event_not_field_updated(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    client.patch(
        f'/api/complaints/{complaint_id}',
        params={'review_action': 'accept'},
        json={'complaint_category': 'Product Defect - Discoloration'},
        headers=auth_headers(reviewer_auth),
    )

    events = _audit_events(complaint_id, reviewer_auth)
    human_review_events = [e for e in events if e['event_type'] == 'HUMAN_REVIEW']
    assert len(human_review_events) == 1
    assert human_review_events[0]['details']['review_action'] == 'accept'
    assert human_review_events[0]['details']['fields_changed'] == ['complaint_category']
    # Must NOT also be double-logged as a generic FIELD_UPDATED
    assert not any(
        e['event_type'] == 'FIELD_UPDATED' and e['details'].get('fields_changed') == ['complaint_category']
        for e in events
    )


def test_ai_review_reject_creates_human_review_event_without_changing_fields(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    response = client.patch(
        f'/api/complaints/{complaint_id}',
        params={'review_action': 'reject', 'rejected_field': 'complaint_category'},
        json={},
        headers=auth_headers(reviewer_auth),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    # No field was changed and status did not move
    assert body['complaint_category'] == created['complaint_category']
    assert body['status'] == 'AI_ANALYZED'

    events = _audit_events(complaint_id, reviewer_auth)
    human_review_events = [e for e in events if e['event_type'] == 'HUMAN_REVIEW']
    assert len(human_review_events) == 1
    assert human_review_events[0]['details'] == {'review_action': 'reject', 'field': 'complaint_category'}
    assert human_review_events[0]['actor_user_id'] == reviewer_auth['user']['id']

    # Reject must never be conflated with an actual field change
    assert not any(e['event_type'] == 'FIELD_UPDATED' for e in events)


def test_ai_review_reject_without_a_field_name_still_logs_a_generic_event(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    response = client.patch(
        f'/api/complaints/{complaint_id}',
        params={'review_action': 'reject'},
        json={},
        headers=auth_headers(reviewer_auth),
    )
    assert response.status_code == 200, response.text

    events = _audit_events(complaint_id, reviewer_auth)
    human_review_events = [e for e in events if e['event_type'] == 'HUMAN_REVIEW']
    assert len(human_review_events) == 1
    assert human_review_events[0]['details'] == {'review_action': 'reject'}


def test_reject_is_rejected_for_submitter_without_edit_permission(submitter_auth, reviewer_auth, other_submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    # The owning submitter can no longer edit once review has started
    response = client.patch(
        f'/api/complaints/{complaint_id}',
        params={'review_action': 'reject'},
        json={},
        headers=auth_headers(submitter_auth),
    )
    assert response.status_code == 403

    events = _audit_events(complaint_id, reviewer_auth)
    assert not any(e['event_type'] == 'HUMAN_REVIEW' for e in events)


def test_copilot_field_update_creates_copilot_update_event(submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    response = client.post(
        '/api/copilot/message',
        json={'complaint_id': complaint_id, 'message': 'Change the severity to Major'},
        headers=auth_headers(submitter_auth),
    )
    assert response.status_code == 200, response.text
    assert response.json()['intent'] == 'UPDATE_FIELD'

    events = _audit_events(complaint_id, submitter_auth)
    copilot_events = [e for e in events if e['event_type'] == 'COPILOT_UPDATE']
    assert len(copilot_events) == 1
    assert copilot_events[0]['details']['fields_changed'] == ['severity']
    assert copilot_events[0]['details']['intent'] == 'UPDATE_FIELD'


def test_mark_ready_creates_ready_for_commit_event(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))

    events = _audit_events(complaint_id, reviewer_auth)
    assert 'READY_FOR_COMMIT' in _event_types(events)


def test_commit_creates_qms_committed_event(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    events = _audit_events(complaint_id, reviewer_auth)
    committed_events = [e for e in events if e['event_type'] == 'QMS_COMMITTED']
    assert len(committed_events) == 1
    assert committed_events[0]['details']['ledger_reference'].startswith('QMS-')


def test_full_lifecycle_produces_expected_event_sequence(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))

    ascending = _audit_events(complaint_id, reviewer_auth, order='asc')
    assert _event_types(ascending) == [
        'COMPLAINT_CREATED',
        'AI_PROCESSING_STARTED',
        'AI_ANALYSIS_COMPLETED',
        'READY_FOR_COMMIT',
        'QMS_COMMITTED',
    ]


def test_audit_ordering_is_deterministic(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    desc = _audit_events(complaint_id, reviewer_auth, order='desc')
    asc = _audit_events(complaint_id, reviewer_auth, order='asc')

    assert [e['id'] for e in desc] == list(reversed([e['id'] for e in asc]))
    timestamps_desc = [e['created_at'] for e in desc]
    assert timestamps_desc == sorted(timestamps_desc, reverse=True)


def test_submitter_can_see_own_complaint_audit(submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.get(f'/api/complaints/{created["id"]}/audit', headers=auth_headers(submitter_auth))
    assert response.status_code == 200


def test_submitter_cannot_see_other_submitters_audit(submitter_auth, other_submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.get(
        f'/api/complaints/{created["id"]}/audit', headers=auth_headers(other_submitter_auth)
    )
    assert response.status_code == 403


def test_audit_endpoint_requires_authentication():
    response = client.get('/api/complaints/1/audit')
    assert response.status_code == 401


def test_reviewer_and_admin_can_see_any_complaint_audit(submitter_auth, reviewer_auth, admin_auth):
    created = _create_complaint(submitter_auth)
    assert client.get(f'/api/complaints/{created["id"]}/audit', headers=auth_headers(reviewer_auth)).status_code == 200
    assert client.get(f'/api/complaints/{created["id"]}/audit', headers=auth_headers(admin_auth)).status_code == 200


def test_audit_events_never_expose_internal_storage_paths(submitter_auth):
    created = _create_complaint(submitter_auth)
    content = (FIXTURES / 'valid_sample.pdf').read_bytes()
    client.post(
        f'/api/uploads/complaint/{created["id"]}',
        files={'file': ('valid_sample.pdf', content, 'application/pdf')},
        headers=auth_headers(submitter_auth),
    )

    events = _audit_events(created['id'], submitter_auth)
    for event in events:
        assert 'stored_filename' not in event['details']
        assert '/uploads/' not in str(event['details'])
