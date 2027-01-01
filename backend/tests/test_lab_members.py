"""Admins add members to the lab; from then on they count for the KPI everywhere the twelve founding members do."""
import pytest
from sqlalchemy import insert
from test_api import client, login, bundle
from test_member_accounts import ORIGIN, sign_in
import lab_members
import store
from mmlab_pipeline import members as roster

NEW = {'name': 'Nguyễn Văn Mới', 'email': 'moinv@uit.edu.vn', 'aliases': ['Van-Moi Nguyen', ' Moi Nguyen ']}


@pytest.fixture
def accounts(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    def clean():
        with store.mutation() as conn:
            conn.execute(lab_members.added.delete())
            conn.execute(store.reports.delete())
        lab_members.refresh()
    clean()
    def as_user(name):
        client.post('/api/logout', headers=ORIGIN)
        assert sign_in(client, name, 'member-pass').status_code == 200
    def as_root():
        client.post('/api/logout', headers=ORIGIN); login(client)
    yield type('A', (), {'root': staticmethod(as_root), 'admin': staticmethod(lambda: as_user('tiepnv')),
                         'member': staticmethod(lambda: as_user('thindv')), 'user': staticmethod(as_user)})
    clean()


def add(client, **change):
    return client.post('/api/members', headers=ORIGIN, json={**NEW, **change})


def test_an_admin_adds_a_member_who_then_appears_everywhere(client, accounts):
    accounts.admin()
    r = add(client)
    assert r.status_code == 200, r.text
    row = r.json()
    assert (row['id'], row['name'], row['email'], row['username'], row['added']) == (13, 'Nguyễn Văn Mới', 'moinv@uit.edu.vn', 'moinv', True)
    assert row['aliases'] == ['Van-Moi Nguyen', 'Moi Nguyen'] and row['role'] == 'member' and row['paused'] is False
    data = client.get('/api/members').json()
    assert len(data['members']) == 13
    assert {m['id']: m['added'] for m in data['members']}[2] is False
    assert any(m['email'] == 'moinv@uit.edu.vn' for m in client.get('/api/reports').json()['directory'])   # the page's roster
    assert any(r['email'] == 'moinv@uit.edu.vn' for r in client.get('/api/ncs').json()['rows'])             # an NCS too
    assert [h['member']['id'] for h in roster.member_matches('Authors: A. Tran, Van-Moi Nguyen')] == [13]      # papers name them
    accounts.user('moinv')                                                                                   # they can sign in
    assert client.get('/api/session').json() == {'username': 'moinv', 'role': 'member', 'memberId': 13, 'name': 'Nguyễn Văn Mới'}


def test_only_staff_add_and_the_input_is_checked(client, accounts):
    accounts.member()
    assert add(client).status_code == 403
    accounts.root()
    for change in ({'email': 'not-an-email'}, {'name': ' '}, {'email': 'thindv@uit.edu.vn'},                  # already a member
                   {'email': 'thindv@gm.uit.edu.vn'},                                                         # sign-in name taken
                   {'email': 'admin@example.com'},                                                            # the root account's name
                   {'aliases': [f'Name {i}' for i in range(9)]}):
        assert add(client, **change).status_code == 422, change
    assert client.post('/api/members', headers=ORIGIN, json={**NEW, 'x': 1}).status_code == 422
    assert len(client.get('/api/members').json()['members']) == 12


def test_reports_may_name_added_members_and_strangers_are_still_refused(client, accounts):
    accounts.root()
    add(client)
    good, bad = bundle(), bundle()
    good['reports'][0]['memberIds'] = [13]
    bad['reports'][0]['memberIds'] = [99]
    assert client.post('/api/reports/import', headers=ORIGIN, json=bad).status_code == 400
    assert client.post('/api/reports/import', headers=ORIGIN, json=good).status_code == 200


def test_only_an_unused_added_member_is_removed(client, accounts):
    accounts.root()
    add(client)
    assert client.delete('/api/members/2', headers=ORIGIN).status_code == 409                                # a founding member
    assert client.delete('/api/members/99', headers=ORIGIN).status_code in (404, 409)
    report = {**bundle()['reports'][0], 'id': 'by-new', 'memberIds': [13], 'memberId': 13}
    with store.mutation() as conn:
        conn.execute(insert(store.reports).values(id='by-new', mailbox=store.mailbox(), payload=report))
    used = client.delete('/api/members/13', headers=ORIGIN)
    assert used.status_code == 409 and 'Tạm vắng' in used.json()['error']                                     # keeps their reports' name
    with store.mutation() as conn:
        conn.execute(store.reports.delete())
    accounts.member()
    assert client.delete('/api/members/13', headers=ORIGIN).status_code == 403
    accounts.admin()
    assert client.delete('/api/members/13', headers=ORIGIN).json() == {'removed': 13}
    assert len(client.get('/api/members').json()['members']) == 12 and all(m['id'] != 13 for m in roster.DIRECTORY)


def test_an_admin_does_not_remove_themselves(client, accounts, monkeypatch):
    accounts.root()
    add(client)
    monkeypatch.setattr('main.MEMBER_ADMIN_USERS', frozenset({'tiepnv', 'moinv'}))
    accounts.user('moinv')
    own = client.delete('/api/members/13', headers=ORIGIN)
    assert own.status_code == 403 and 'chính mình' in own.json()['error']
    assert client.get('/api/session').json()['role'] == 'admin'
    accounts.admin()                                                                                         # another admin may
    assert client.delete('/api/members/13', headers=ORIGIN).status_code == 200


def test_another_process_sees_a_member_added_elsewhere(client, accounts):
    with store.mutation() as conn:                                                                           # as if the API of another process added it
        conn.execute(insert(lab_members.added).values(id=13, name='Lê Thị Khác', email='khaclt@uit.edu.vn', aliases=['Khac Le'],
                                                      added_by='admin', added_at='2026-10-06T10:00:00+07:00'))
    assert all(m['id'] != 13 for m in roster.DIRECTORY)
    lab_members._loaded['at'] = 0
    lab_members.refresh_if_stale()                                                                           # the worker does this every round
    assert any(m['id'] == 13 and m['aliases'] == ['Khac Le'] for m in roster.DIRECTORY)
    assert [m for m in roster.DIRECTORY][:12] == list(roster.BASE)                                           # the founding members keep their place
