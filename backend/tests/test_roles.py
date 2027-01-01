"""root (the shared "mmlab" account), admin (tiepnv) and member: who may do what."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from test_api import client, login, bundle
from test_member_accounts import ORIGIN, sign_in
import main

PERIOD = '2026-09'


@pytest.fixture
def accounts(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://reports.example.test/reporter')
    def as_root():
        client.post('/api/logout', headers=ORIGIN); login(client)
    def as_user(name):
        client.post('/api/logout', headers=ORIGIN)
        assert sign_in(client, name, 'member-pass').status_code == 200
    return SimpleNamespace(root=as_root, admin=lambda: as_user('tiepnv'), member=lambda: as_user('thindv'))


def test_each_account_gets_its_role(client, accounts):
    accounts.root()
    assert client.get('/api/session').json()['role'] == 'root'
    accounts.admin()
    assert client.get('/api/session').json()['role'] == 'admin'
    accounts.member()
    assert client.get('/api/session').json()['role'] == 'member'


def test_the_server_decides_the_role_not_the_cookie():
    def who(**session):
        return main.principal(SimpleNamespace(session=session))['role']
    assert who(user='admin', role='root') == 'root'
    assert who(user='admin', role='admin') == 'root'          # session opened before roots existed
    assert who(user='tiepnv', role='admin', memberId=1) == 'admin'
    assert who(user='tiepnv', role='member', memberId=1) == 'admin'
    assert who(user='thindv', role='member', memberId=2) == 'member'
    assert who(user='thindv', role='admin', memberId=2) == 'member'
    for forged in (dict(user='thindv', role='root', memberId=2), dict(user='tiepnv', role='root', memberId=1),
                   dict(user='admin', role='member'), dict(user='nobody', role='root'), dict(role='root')):
        with pytest.raises(HTTPException) as error:
            main.principal(SimpleNamespace(session=forged))
        assert error.value.status_code == 401


def test_json_import_is_for_root_only(client, accounts):
    accounts.member()
    assert client.post('/api/reports/import', headers=ORIGIN, json=bundle()).status_code == 403
    accounts.admin()
    assert client.post('/api/reports/import', headers=ORIGIN, json=bundle()).status_code == 403
    accounts.root()
    assert client.post('/api/reports/import', headers=ORIGIN, json=bundle()).status_code == 200


def test_admin_and_root_manage_members_mail_and_the_school_form(client, accounts):
    for who in (accounts.admin, accounts.root):
        who()
        assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId': 2}).status_code == 200      # for any member
        assert client.get(f'/api/monthly/{PERIOD}/school-form').status_code != 403
        assert client.post(f'/api/monthly/{PERIOD}/mail-preview', headers=ORIGIN, json={'kind': 'reminder', 'revision': 0}).status_code != 403
        assert client.get(f'/api/monthly/{PERIOD}?fresh=true').status_code == 200
        assert client.get('/api/sheet-sync').status_code != 403
        assert 'schoolSummary' in client.get(f'/api/monthly/{PERIOD}').json()


def test_a_member_only_reads_and_edits_their_own(client, accounts):
    accounts.member()
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId': 2}).status_code == 200       # their own link
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId': 3}).status_code == 403       # not someone else's
    assert client.get(f'/api/monthly/{PERIOD}/school-form').status_code == 403
    assert client.post(f'/api/monthly/{PERIOD}/mail-preview', headers=ORIGIN, json={'kind': 'reminder', 'revision': 0}).status_code == 403
    assert client.post(f'/api/monthly/{PERIOD}/mail-send', headers=ORIGIN, json={'token': 'x' * 20}).status_code == 403
    assert client.put(f'/api/monthly/{PERIOD}', headers=ORIGIN, json={'revision': 0, 'strategyLabel': 'x', 'signatory': 'y', 'sections': {'a1': 'z', 'b1': ''}}).status_code == 403
    assert client.get('/api/sheet-sync').status_code == 403
    assert client.post('/api/sheet-sync', headers=ORIGIN).status_code == 403
    assert client.post('/api/gmail/sync', headers=ORIGIN).status_code == 403
    assert client.get(f'/api/monthly/{PERIOD}?fresh=true').status_code == 403


def test_a_member_sees_the_report_text_but_not_the_statistics_or_review_notes(client, accounts):
    accounts.root()
    staff = client.get(f'/api/monthly/{PERIOD}').json()
    accounts.member()
    seen = client.get(f'/api/monthly/{PERIOD}').json()
    assert set(seen) <= set(main.MEMBER_DRAFT_FIELDS) and {'period', 'planPeriod', 'sections', 'revision'} <= set(seen)
    for hidden in ('schoolSummary', 'legacyDraft', 'syncNotes', '_sourceBase', 'reviewNotes', 'scopusTarget', 'paperScope'):
        assert hidden in staff or hidden in ('legacyDraft', 'syncNotes', '_sourceBase')
        assert hidden not in seen
    assert seen['sections'] == staff['sections']
