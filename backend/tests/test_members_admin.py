"""Admins set who is away and who else is an admin. Both are kept in the database."""
import pytest
from sqlalchemy import delete
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in
import main
import member_policy
import report_mailing
import store


@pytest.fixture
def accounts(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{"7": {"from": "2026-09", "until": null}}')   # the initial default
    def clean():
        with store.mutation() as conn:
            conn.execute(delete(store.workflow_settings).where(store.workflow_settings.c.key.in_(
                [member_policy.SETTING_PAUSES, member_policy.SETTING_ADMINS])))
        member_policy.reset_cache()
    clean()
    def as_user(name):
        client.post('/api/logout', headers=ORIGIN)
        assert sign_in(client, name, 'member-pass').status_code == 200
    def as_root():
        client.post('/api/logout', headers=ORIGIN); login(client)
    yield type('A', (), {'root': staticmethod(as_root), 'admin': staticmethod(lambda: as_user('tiepnv')),
                         'member': staticmethod(lambda: as_user('thindv')), 'user': staticmethod(as_user)})
    clean()


def row(client, member_id):
    return next(m for m in client.get('/api/members').json()['members'] if m['id'] == member_id)


def test_the_list_shows_roles_and_pauses_to_staff_only(client, accounts):
    accounts.member()
    assert client.get('/api/members').status_code == 403
    accounts.admin()
    data = client.get('/api/members').json()
    assert len(data['members']) == 12 and data['you'] == 1
    assert row(client, 1)['role'] == 'admin' and row(client, 2)['role'] == 'member'
    assert row(client, 7)['paused'] is True and row(client, 7)['pause'] == {'from': '2026-09', 'until': None}
    accounts.root()
    assert client.get('/api/members').json()['you'] is None


def test_an_admin_marks_a_member_away_and_back(client, accounts):
    accounts.admin()
    r = client.put('/api/members/3/pause', headers=ORIGIN, json={'paused': True, 'from': '2026-10', 'until': '2026-12'})
    assert r.status_code == 200 and r.json()['pause'] == {'from': '2026-10', 'until': '2026-12'}
    assert member_policy.active(3, '2026-09') and not member_policy.active(3, '2026-11') and member_policy.active(3, '2027-01')
    assert row(client, 7)['pause'] == {'from': '2026-09', 'until': None}                      # the others are kept
    assert '2' not in member_policy.pauses()
    # away from now on, no end date
    r = client.put('/api/members/2/pause', headers=ORIGIN, json={'paused': True}).json()
    assert r['pause'] == {'from': member_policy.current_period(), 'until': None} and r['paused'] is True
    # back again
    r = client.put('/api/members/3/pause', headers=ORIGIN, json={'paused': False}).json()
    assert r['pause'] is None and r['paused'] is False and member_policy.active(3, '2026-11')
    assert '3' not in member_policy.pauses() and '7' in member_policy.pauses()


def test_an_away_member_leaves_the_mailing_list_and_comes_back(client, accounts):
    accounts.admin()
    before = {m['email'] for m in member_policy.active_members()}
    assert 'vund@uit.edu.vn' in before
    client.put('/api/members/3/pause', headers=ORIGIN, json={'paused': True, 'from': '2026-01'})
    assert 'vund@uit.edu.vn' not in report_mailing.recipients()
    client.put('/api/members/3/pause', headers=ORIGIN, json={'paused': False})
    assert 'vund@uit.edu.vn' in report_mailing.recipients()


def test_pause_input_is_validated(client, accounts):
    accounts.admin()
    put = lambda mid, body: client.put(f'/api/members/{mid}/pause', headers=ORIGIN, json=body)
    assert put(3, {'paused': True, 'from': '2026-10', 'until': '2026-09'}).status_code == 422     # ends before it starts
    assert put(3, {'paused': True, 'until': '2000-01'}).status_code == 422                         # before the default start (this month)
    assert put(3, {'paused': True, 'from': '2026-13'}).status_code == 422
    assert put(3, {'paused': True, 'from': 'soon'}).status_code == 422
    assert put(3, {'paused': 'yes'}).status_code == 422
    assert put(3, {'paused': True, 'extra': 1}).status_code == 422
    assert put(99, {'paused': True}).status_code == 404
    assert '3' not in member_policy.pauses()


def test_a_member_cannot_change_anything(client, accounts):
    accounts.member()
    assert client.put('/api/members/3/pause', headers=ORIGIN, json={'paused': True}).status_code == 403
    assert client.put('/api/members/3/role', headers=ORIGIN, json={'role': 'admin'}).status_code == 403
    assert '3' not in member_policy.pauses()


def test_an_admin_changes_others_roles_and_the_change_applies_at_once(client, accounts):
    accounts.user('thindv')
    assert client.get('/api/session').json()['role'] == 'member'
    accounts.admin()
    r = client.put('/api/members/2/role', headers=ORIGIN, json={'role': 'admin'})
    assert r.status_code == 200 and r.json()['role'] == 'admin'
    accounts.user('thindv')                                                   # a new sign-in is an admin now
    assert client.get('/api/session').json()['role'] == 'admin'
    assert client.get('/api/members').status_code == 200
    own = client.put('/api/members/2/role', headers=ORIGIN, json={'role': 'member'})                          # but not their own role
    assert own.status_code == 403 and 'chính mình' in own.json()['error'] and row(client, 2)['role'] == 'admin'
    accounts.admin()
    assert client.put('/api/members/2/role', headers=ORIGIN, json={'role': 'member'}).json()['role'] == 'member'
    accounts.user('thindv')
    assert client.get('/api/session').json()['role'] == 'member'


def test_demoting_takes_effect_on_a_signed_in_session(client, accounts):
    accounts.admin()
    assert client.get('/api/members').status_code == 200
    main_client = client
    # root demotes tiepnv in another browser; his open session loses admin rights on the next request
    member_policy.update_admins(lambda names: [n for n in names if n != 'tiepnv'], lambda: sorted(main.MEMBER_ADMIN_USERS))
    assert main_client.get('/api/members').status_code == 403
    assert main_client.get('/api/session').json()['role'] == 'member'


def test_role_input_is_validated(client, accounts):
    accounts.root()
    for body in ({'role': 'root'}, {'role': 'superuser'}, {}, {'role': 'admin', 'x': 1}):
        assert client.put('/api/members/2/role', headers=ORIGIN, json=body).status_code == 422
    assert client.put('/api/members/99/role', headers=ORIGIN, json={'role': 'admin'}).status_code == 404
    assert row(client, 2)['role'] == 'member'


def test_without_a_stored_list_the_environment_decides(client, accounts):
    accounts.root()
    assert row(client, 1)['role'] == 'admin'                                   # ADMIN_MEMBERS default: tiepnv
    client.put('/api/members/1/role', headers=ORIGIN, json={'role': 'member'})
    assert row(client, 1)['role'] == 'member' and row(client, 2)['role'] == 'member'
    client.put('/api/members/2/role', headers=ORIGIN, json={'role': 'admin'})
    assert row(client, 1)['role'] == 'member' and row(client, 2)['role'] == 'admin'
