from tests.conftest import auth_headers, client


def test_register_creates_submitter_by_default():
    response = client.post(
        '/api/auth/register',
        json={'email': 'newuser@test.com', 'password': 'password123', 'full_name': 'New User'},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body['user']['role'] == 'SUBMITTER'
    assert 'access_token' in body


def test_register_duplicate_email_rejected(submitter_auth):
    response = client.post(
        '/api/auth/register',
        json={'email': 'submitter@test.com', 'password': 'password123', 'full_name': 'Dup'},
    )
    assert response.status_code == 409


def test_login_with_correct_credentials():
    client.post(
        '/api/auth/register',
        json={'email': 'login-test@test.com', 'password': 'correct-password', 'full_name': 'Login Test'},
    )
    response = client.post('/api/auth/login', json={'email': 'login-test@test.com', 'password': 'correct-password'})
    assert response.status_code == 200
    assert 'access_token' in response.json()


def test_login_with_wrong_password_rejected():
    client.post(
        '/api/auth/register',
        json={'email': 'login-test2@test.com', 'password': 'correct-password', 'full_name': 'Login Test'},
    )
    response = client.post('/api/auth/login', json={'email': 'login-test2@test.com', 'password': 'wrong-password'})
    assert response.status_code == 401


def test_login_with_unknown_email_rejected():
    response = client.post('/api/auth/login', json={'email': 'nobody@test.com', 'password': 'whatever123'})
    assert response.status_code == 401


def test_me_requires_authentication():
    response = client.get('/api/auth/me')
    assert response.status_code == 401


def test_me_returns_current_user(submitter_auth):
    response = client.get('/api/auth/me', headers=auth_headers(submitter_auth))
    assert response.status_code == 200
    assert response.json()['email'] == 'submitter@test.com'


def test_invalid_token_rejected():
    response = client.get('/api/auth/me', headers={'Authorization': 'Bearer not-a-real-token'})
    assert response.status_code == 401


def test_admin_can_create_elevated_user(admin_auth):
    response = client.post(
        '/api/auth/admin/users',
        json={'email': 'promoted@test.com', 'password': 'password123', 'full_name': 'Promoted', 'role': 'QA_REVIEWER'},
        headers=auth_headers(admin_auth),
    )
    assert response.status_code == 201, response.text
    assert response.json()['role'] == 'QA_REVIEWER'


def test_non_admin_cannot_create_elevated_user(submitter_auth):
    response = client.post(
        '/api/auth/admin/users',
        json={'email': 'blocked@test.com', 'password': 'password123', 'full_name': 'Blocked', 'role': 'ADMIN'},
        headers=auth_headers(submitter_auth),
    )
    assert response.status_code == 403
