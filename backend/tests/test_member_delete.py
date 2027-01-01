"""A member deletes a mail they sent by mistake that the system took in by itself; never someone else's, never one an
admin has already checked."""
from sqlalchemy import select
from test_api import client, login
from test_monthly import paper
from test_member_accounts import sign_in, ORIGIN
import store


def seed():
    rows = [paper(id='mine', sender='"Nguyễn Thành, Danh" <danhnt@uit.edu.vn>', memberId=6, memberIds=[6, 2],
                  authors='Thanh-Danh Nguyen, Dang Thin'),
            paper(id='co-author', sender='Dang Thin <thindv@uit.edu.vn>', memberId=2, memberIds=[2, 6],
                  authors='Dang Thin, Thanh-Danh Nguyen', title='Thin reported it'),
            paper(id='month', type='Báo cáo tháng', title='Báo cáo tháng 10/2026', date='2026-10-25', sender='danhnt@uit.edu.vn',
                  memberId=6, memberIds=[6], monthlyTasks={'done': None, 'planned': ['Viết bài']}),
            paper(id='manual', source='manual', sender='', memberId=6, memberIds=[6], title='Typed in the own link'),
            paper(id='checked', sender='danhnt@uit.edu.vn', memberId=6, memberIds=[6], title='Checked by the admin',
                  adminEditedAt='2026-10-20T00:00:00+00:00', adminEditedBy='tiepnv')]
    with store.mutation() as conn:
        conn.execute(store.reports.delete())
        for row in rows:
            conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))


def flags(client):
    return {r['id']: r.get('canDelete') for r in client.get('/api/reports').json()['reports']}


def remove(client, ident, revision=0, mine=True):
    return client.request('DELETE', f'/api/reports/{ident}' + ('/mine' if mine else ''), headers=ORIGIN, json={'revision': revision})


def test_member_deletes_only_what_they_sent_and_no_admin_checked(client):
    seed()
    assert sign_in(client, 'danhnt').status_code == 200
    assert flags(client) == {'mine': True, 'co-author': False, 'month': True, 'manual': True, 'checked': False}
    assert remove(client, 'co-author').status_code == 403          # named as a co-author, but Thìn sent it
    assert remove(client, 'checked').status_code == 409
    assert remove(client, 'mine', mine=False).status_code == 403   # the admin route stays admin-only
    assert remove(client, 'mine', revision=5).status_code == 409   # an older copy of the report
    for ident in ('mine', 'month', 'manual'):
        assert remove(client, ident).json() == {'deleted': True}
    assert set(flags(client)) == {'co-author', 'checked'}
    with store.engine.connect() as conn:
        payload = conn.execute(select(store.reports.c.payload).where(store.reports.c.id == 'mine')).scalar_one()
    assert payload['deletedBy'] == 'danhnt' and payload['deletedAt']
    assert remove(client, 'mine', revision=1).status_code == 404


def test_after_their_own_edit_the_member_can_still_delete(client):
    seed()
    sign_in(client, 'danhnt')
    edited = client.put('/api/reports/month/mine', headers=ORIGIN, json={'revision': 0, 'title': 'Báo cáo tháng 10/2026, sửa'})
    assert edited.status_code == 200, edited.text
    assert edited.json()['report']['canDelete'] is True
    assert remove(client, 'month', revision=1).json() == {'deleted': True}


def test_admins_keep_their_own_route(client):
    seed()
    assert sign_in(client, 'tiepnv').json()['role'] == 'admin'
    assert 'canDelete' not in client.get('/api/reports').json()['reports'][0]
    assert remove(client, 'mine').status_code == 403
    assert remove(client, 'checked', mine=False).json() == {'deleted': True}
    client.post('/api/logout', headers=ORIGIN)
    login(client)
    assert remove(client, 'mine').status_code == 403


def restore(client, ident, revision):
    return client.post(f'/api/reports/{ident}/restore', headers=ORIGIN, json={'revision': revision})


def test_admin_lists_deleted_reports_and_restores_one(client):
    seed()
    sign_in(client, 'danhnt')
    assert remove(client, 'mine').json() == {'deleted': True}
    assert client.get('/api/reports/deleted').status_code == 403          # members cannot see or undo deletions
    assert restore(client, 'mine', 1).status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    sign_in(client, 'tiepnv')
    listed = client.get('/api/reports/deleted').json()['reports']
    assert [r['id'] for r in listed] == ['mine'] and listed[0]['deletedBy'] == 'danhnt'
    assert restore(client, 'mine', 0).status_code == 409                   # an older copy of the report
    back = restore(client, 'mine', 1)
    assert back.status_code == 200, back.text
    report = back.json()['report']
    assert 'deletedAt' not in report and report['reportVersion'] == 2
    assert report['deletionHistory'][0]['deletedBy'] == 'danhnt' and report['deletionHistory'][0]['restoredBy'] == 'tiepnv'
    assert 'mine' in {r['id'] for r in client.get('/api/reports').json()['reports']}
    assert client.get('/api/reports/deleted').json()['reports'] == []
    assert restore(client, 'mine', 2).status_code == 404                   # not deleted any more


def test_a_rescan_keeps_who_deleted_and_restored_it(client):
    import hashlib
    from test_api import bundle
    from models import Bundle
    data = bundle()
    source = data['reports'][0]
    ident = 'imap-' + hashlib.sha256(source['sourceId'].encode()).hexdigest()
    with store.mutation() as conn:
        conn.execute(store.reports.delete())
        conn.execute(store.insert(store.reports).values(id=ident, mailbox=store.mailbox(), payload=paper(id=ident)))
    login(client)
    assert remove(client, ident, mine=False).json() == {'deleted': True}
    assert restore(client, ident, 1).status_code == 200
    store.ingest(Bundle.model_validate(data))
    with store.engine.connect() as conn:
        payload = conn.execute(select(store.reports.c.payload).where(store.reports.c.id == ident)).scalar_one()
    assert payload['title'] == source['title'] != paper()['title']                # the rescan did overwrite the record
    assert not payload.get('deletedAt') and payload['deletionHistory'][0]['restoredBy'] == 'admin'


def monthly_mail(uid):
    from email.message import EmailMessage
    from imap_fetch import analyze
    message = EmailMessage()
    message['Subject'] = 'Re: [MMLab] Báo cáo công tác tháng 10/2026'
    message['From'] = 'danhnt@uit.edu.vn'
    message['Message-ID'] = '<sent-by-mistake@uit.edu.vn>'
    message.set_content('Đã:\n- Viết nhầm bài XYZ\nSẽ:\n- Nộp nhầm bài XYZ')
    return analyze(message.as_bytes(), f'imap:{store.mailbox()}:INBOX:123:{uid}', '2026-10-25T16:00:00+07:00')['report']


def test_a_deleted_monthly_mail_stays_out_of_the_month_although_gmail_still_has_it(client):
    """The mail stays in Gmail (the app only reads it): neither the next scan nor "Tổng hợp lại" brings the report back."""
    from test_api import bundle
    from models import Bundle

    def scan(report):
        data = bundle()
        data['reports'] = [report]
        store.ingest(Bundle.model_validate(data), workflow=True)

    def month(fresh):
        return repr(client.get('/api/monthly/2026-10' + ('?fresh=true' if fresh else '')).json())

    with store.mutation() as conn:
        conn.execute(store.reports.delete())
    scan(monthly_mail(18))
    login(client)
    draft = client.get('/api/monthly/2026-10').json()
    saved = client.put('/api/monthly/2026-10', headers=ORIGIN, json={key: draft[key] for key in ('revision', 'strategyLabel', 'signatory', 'sections')})
    assert saved.status_code == 200, saved.text
    assert 'XYZ' in month(fresh=False)
    client.post('/api/logout', headers=ORIGIN)
    sign_in(client, 'danhnt')
    [mine] = [r for r in client.get('/api/reports').json()['reports'] if r['type'] == 'Báo cáo tháng']
    assert remove(client, mine['id']).json() == {'deleted': True}
    scan(monthly_mail(18))
    scan(monthly_mail(99))          # Gmail gave the same mail a new UID
    client.post('/api/logout', headers=ORIGIN)
    login(client)
    assert client.get('/api/reports').json()['reports'] == []
    assert 'XYZ' not in month(fresh=False) and 'XYZ' not in month(fresh=True)
