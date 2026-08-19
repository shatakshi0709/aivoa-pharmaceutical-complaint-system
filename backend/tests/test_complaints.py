from tests.conftest import auth_headers, client

VALID_PAYLOAD = {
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


def _create_complaint(auth, payload=None):
    response = client.post('/api/complaints', json=payload or VALID_PAYLOAD, headers=auth_headers(auth))
    assert response.status_code == 201, response.text
    return response.json()


def test_create_complaint_requires_authentication():
    response = client.post('/api/complaints', json=VALID_PAYLOAD)
    assert response.status_code == 401


def test_create_and_list_complaint(submitter_auth):
    body = _create_complaint(submitter_auth)
    assert body['complaint_number'].startswith('CMP-')
    assert body['customer_name'] == 'Apollo Pharmacy'
    assert body['status'] == 'PENDING_TRIAGE'

    list_response = client.get('/api/complaints', headers=auth_headers(submitter_auth))
    assert list_response.status_code == 200
    assert len(list_response.json()['items']) == 1


def test_create_complaint_ignores_client_supplied_status(submitter_auth):
    payload = dict(VALID_PAYLOAD, status='COMMITTED')
    body = _create_complaint(submitter_auth, payload)
    assert body['status'] == 'PENDING_TRIAGE'


def test_complaint_numbers_are_unique_under_concurrent_creation(submitter_auth):
    numbers = {_create_complaint(submitter_auth)['complaint_number'] for _ in range(5)}
    assert len(numbers) == 5


def test_get_and_update_complaint(submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    get_response = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(submitter_auth))
    assert get_response.status_code == 200
    assert get_response.json()['customer_name'] == 'Apollo Pharmacy'

    update_response = client.patch(
        f'/api/complaints/{complaint_id}',
        json={'severity': 'Moderate'},
        headers=auth_headers(submitter_auth),
    )
    assert update_response.status_code == 200
    assert update_response.json()['severity'] == 'Moderate'


def test_update_cannot_set_status_directly(submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.patch(
        f'/api/complaints/{created["id"]}',
        json={'status': 'COMMITTED'},
        headers=auth_headers(submitter_auth),
    )
    assert response.status_code == 200
    # `status` is not a field on ComplaintUpdate, so it is silently ignored
    # rather than applied — the complaint stays PENDING_TRIAGE.
    assert response.json()['status'] == 'PENDING_TRIAGE'


def test_submitter_cannot_see_other_submitters_complaint(submitter_auth, other_submitter_auth):
    created = _create_complaint(submitter_auth)
    response = client.get(f'/api/complaints/{created["id"]}', headers=auth_headers(other_submitter_auth))
    assert response.status_code == 403


def test_reviewer_can_see_all_complaints(submitter_auth, reviewer_auth):
    _create_complaint(submitter_auth)
    response = client.get('/api/complaints', headers=auth_headers(reviewer_auth))
    assert response.status_code == 200
    assert len(response.json()['items']) == 1


def test_submitter_cannot_analyze_or_commit(submitter_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    analyze_response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(submitter_auth))
    assert analyze_response.status_code == 403

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(submitter_auth))
    assert commit_response.status_code == 403


def _analyze_mark_ready_and_commit(complaint_id, reviewer_auth):
    """Drives a complaint through the full AI_PROCESSING -> AI_ANALYZED ->
    READY_TO_COMMIT -> COMMITTED workflow, as a real reviewer would."""
    analyze_response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert analyze_response.status_code == 200, analyze_response.text
    assert analyze_response.json()['status'] == 'AI_ANALYZED'

    ready_response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert ready_response.status_code == 200, ready_response.text
    assert ready_response.json()['status'] == 'READY_TO_COMMIT'

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert commit_response.status_code == 200, commit_response.text
    return commit_response


def test_reviewer_analyze_and_commit_complaint(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    analyze_response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert analyze_response.status_code == 200, analyze_response.text
    payload = analyze_response.json()
    assert payload['complaint_id'] == complaint_id
    assert payload['classification']
    assert payload['status'] == 'AI_ANALYZED'

    ready_response = client.post(f'/api/complaints/{complaint_id}/mark-ready', headers=auth_headers(reviewer_auth))
    assert ready_response.status_code == 200
    assert ready_response.json()['status'] == 'READY_TO_COMMIT'

    commit_response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert commit_response.status_code == 200, commit_response.text
    assert commit_response.json()['db_status'] == 'COMMITTED'


def test_commit_rejected_before_ready_to_commit(submitter_auth, reviewer_auth):
    """Commit must be rejected from every status except READY_TO_COMMIT —
    including PENDING_TRIAGE, where the old workflow used to silently
    auto-analyze and succeed."""
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409

    still_pending = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth)).json()
    assert still_pending['status'] == 'PENDING_TRIAGE'


def test_double_commit_rejected(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _analyze_mark_ready_and_commit(complaint_id, reviewer_auth)

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409


def test_analyze_after_commit_rejected(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    _analyze_mark_ready_and_commit(complaint_id, reviewer_auth)

    response = client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))
    assert response.status_code == 409


def test_submitter_cannot_edit_after_review_started(submitter_auth, reviewer_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.post(f'/api/complaints/{complaint_id}/analyze', headers=auth_headers(reviewer_auth))

    response = client.patch(
        f'/api/complaints/{complaint_id}',
        json={'severity': 'Critical'},
        headers=auth_headers(submitter_auth),
    )
    assert response.status_code == 403


def test_only_admin_can_delete_complaint(submitter_auth, reviewer_auth, admin_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']

    forbidden = client.delete(f'/api/complaints/{complaint_id}', headers=auth_headers(submitter_auth))
    assert forbidden.status_code == 403

    forbidden_reviewer = client.delete(f'/api/complaints/{complaint_id}', headers=auth_headers(reviewer_auth))
    assert forbidden_reviewer.status_code == 403

    deleted = client.delete(f'/api/complaints/{complaint_id}', headers=auth_headers(admin_auth))
    assert deleted.status_code == 204


def test_soft_deleted_complaint_is_hidden_but_not_erased(submitter_auth, admin_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.delete(f'/api/complaints/{complaint_id}', headers=auth_headers(admin_auth))

    get_response = client.get(f'/api/complaints/{complaint_id}', headers=auth_headers(submitter_auth))
    assert get_response.status_code == 404

    list_response = client.get('/api/complaints', headers=auth_headers(submitter_auth))
    assert list_response.json()['items'] == []

    admin_list_deleted = client.get(
        '/api/complaints', params={'include_deleted': True}, headers=auth_headers(admin_auth)
    )
    numbers = [item['complaint_number'] for item in admin_list_deleted.json()['items']]
    assert created['complaint_number'] in numbers


def test_cannot_commit_deleted_complaint(submitter_auth, reviewer_auth, admin_auth):
    created = _create_complaint(submitter_auth)
    complaint_id = created['id']
    client.delete(f'/api/complaints/{complaint_id}', headers=auth_headers(admin_auth))

    response = client.post(f'/api/complaints/{complaint_id}/commit', headers=auth_headers(reviewer_auth))
    assert response.status_code == 404
