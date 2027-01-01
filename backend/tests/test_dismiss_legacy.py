import pytest
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in
import monthly_report
import monthly_service
import store


@pytest.fixture
def old_draft(client):
    """A draft saved before auto-sync existed: it has no baseline, so reading it keeps a legacy copy for comparison."""
    with store.engine.begin() as db:
        db.execute(monthly_service.drafts.delete())
    report = monthly_report.compose([], '2026-09')
    report['revision'] = 0
    with store.mutation() as conn:
        conn.execute(store.insert(monthly_service.drafts).values(period='2026-09', payload=report, revision=0))


def test_dismissing_the_legacy_copy_is_permanent_and_keeps_the_draft(client, old_draft):
    login(client)
    before = client.get('/api/monthly/2026-09').json()
    assert 'legacyDraft' in before
    r = client.post('/api/monthly/2026-09/dismiss-legacy', headers=ORIGIN)
    assert r.status_code == 200, r.text
    after = r.json()
    assert 'legacyDraft' not in after and after['revision'] > before['revision'] and after['sections'] == before['sections']
    for _ in range(2):  # it does not come back on later reads
        assert 'legacyDraft' not in client.get('/api/monthly/2026-09').json()
    again = client.post('/api/monthly/2026-09/dismiss-legacy', headers=ORIGIN).json()
    assert again['revision'] == after['revision']  # nothing left to remove: no needless revision bump


def test_only_an_admin_can_dismiss_it(client, old_draft, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    assert client.post('/api/monthly/2026-09/dismiss-legacy', headers=ORIGIN).status_code == 401
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.post('/api/monthly/2026-09/dismiss-legacy', headers=ORIGIN).status_code == 403
    assert 'legacyDraft' not in client.get('/api/monthly/2026-09').json()  # a member is not shown it
    login(client)
    assert 'legacyDraft' in client.get('/api/monthly/2026-09').json()      # and the refused request removed nothing
    assert client.post('/api/monthly/2026-9/dismiss-legacy', headers=ORIGIN).status_code == 422
