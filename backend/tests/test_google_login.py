import pytest
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in
import google_login
from mmlab_pipeline.members import DIRECTORY


def google(client, credential='token'):
    return client.post('/api/login/google', headers=ORIGIN, json={'credential': credential})


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'client.apps.googleusercontent.com')


def fake_claims(monkeypatch, **claims):
    from google.oauth2 import id_token
    base = {'iss': 'https://accounts.google.com', 'email_verified': True}
    monkeypatch.setattr(id_token, 'verify_oauth2_token', lambda token, request, audience: {**base, **claims})


def test_google_disabled_until_client_id_is_set(client):
    assert client.get('/api/auth/config').json() == {'googleClientId': None}
    assert google(client).status_code == 404


def test_every_member_email_signs_in_with_google(client, configured, monkeypatch):
    assert client.get('/api/auth/config').json() == {'googleClientId': 'client.apps.googleusercontent.com'}
    for member in DIRECTORY:
        fake_claims(monkeypatch, email=member['email'].upper())
        response = google(client)
        assert response.status_code == 200, response.text
        name = member['email'].split('@')[0]
        assert response.json() == {'username': name, 'role': 'admin' if name == 'tiepnv' else 'member',
                                   'memberId': member['id'], 'name': member['name']}
        assert client.get('/api/session').json() == response.json()
        client.post('/api/logout', headers=ORIGIN)


def test_google_rejects_strangers_unverified_and_bad_tokens(client, configured, monkeypatch):
    for claims in ({'email': 'stranger@gmail.com'}, {'email': 'thindv@uit.edu.vn', 'email_verified': False},
                   {'email': 'thindv@uit.edu.vn', 'iss': 'https://evil.test'}, {}):
        fake_claims(monkeypatch, **claims)
        assert google(client).status_code == 401
    monkeypatch.undo()
    monkeypatch.setenv('GOOGLE_CLIENT_ID', 'client.apps.googleusercontent.com')
    assert google(client, 'not-a-jwt').status_code == 401  # signature/format check happens before any network call
    assert client.get('/api/session').status_code == 401
    assert client.post('/api/login/google', json={'credential': 'x'}).status_code == 403


def test_extra_gmail_addresses_and_shared_password_disabled(client, configured, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'shared-pass')
    monkeypatch.setenv('MEMBER_GOOGLE_EMAILS_JSON', '{"2": ["Thin.Personal@gmail.com"]}')
    fake_claims(monkeypatch, email='thin.personal@gmail.com')
    assert google(client).json()['memberId'] == 2
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'thindv', 'shared-pass').status_code == 401  # shared member password off once Google is on
    login(client)  # admin password remains the recovery path
    client.post('/api/logout', headers=ORIGIN)
    monkeypatch.delenv('GOOGLE_CLIENT_ID')
    assert sign_in(client, 'thindv', 'shared-pass').status_code == 200


def test_email_mapping_must_be_unambiguous(monkeypatch):
    monkeypatch.setenv('MEMBER_GOOGLE_EMAILS_JSON', '{"2": ["tiepnv@uit.edu.vn"]}')
    with pytest.raises(ValueError):
        google_login.member_emails()
    monkeypatch.setenv('MEMBER_GOOGLE_EMAILS_JSON', '{"99": ["a@gmail.com"]}')
    with pytest.raises(ValueError):
        google_login.member_emails()
