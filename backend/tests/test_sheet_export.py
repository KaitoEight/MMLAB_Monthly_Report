import pytest
from test_api import client, login
from test_member_accounts import ORIGIN, seed, sign_in
import member_policy

AUTH = {'Authorization': 'Bearer sheet-secret'}


@pytest.fixture
def sheet(monkeypatch):
    monkeypatch.setenv('SHEET_SYNC_TOKEN', 'sheet-secret')
    monkeypatch.setenv('SHEET_SYNC_FROM', '2026-09')
    monkeypatch.setattr(member_policy, 'current_period', lambda: '2026-10')


def test_endpoint_does_not_exist_without_a_token_and_rejects_wrong_ones(client, monkeypatch):
    monkeypatch.delenv('SHEET_SYNC_TOKEN', raising=False)
    monkeypatch.delenv('SHEET_SYNC_TOKEN_FILE', raising=False)
    assert client.get('/api/sheet-export', headers=AUTH).status_code == 404
    monkeypatch.setenv('SHEET_SYNC_TOKEN', 'sheet-secret')
    assert client.get('/api/sheet-export').status_code == 401
    assert client.get('/api/sheet-export', headers={'Authorization': 'Bearer nope'}).status_code == 401
    assert client.get('/api/sheet-export', headers={'Authorization': 'Basic sheet-secret'}).status_code == 401
    login(client)  # an admin session is not a substitute for the token
    assert client.get('/api/sheet-export').status_code == 401


def test_wrong_tokens_are_rate_limited_but_good_requests_are_not_counted(client, sheet):
    for _ in range(10):
        assert client.get('/api/sheet-export', headers={'Authorization': 'Bearer nope'}).status_code == 401
    assert client.get('/api/sheet-export', headers={'Authorization': 'Bearer nope'}).status_code == 429
    assert client.get('/api/sheet-export', headers=AUTH).status_code == 429  # same address stays blocked


def test_export_rows_follow_the_sheet_layout(client, sheet):
    seed()
    r = client.get('/api/sheet-export', headers=AUTH)
    assert r.status_code == 200, r.text
    data = r.json()
    assert list(data['months']) == ['2026-09', '2026-10'] and data['unchanged'] is False
    results = data['months']['2026-09']['results']
    # one row per credited member of each work (thin-paper credits Thìn and Huy); the monthly report itself is not a result row
    assert [(row[1], row[3]) for row in results] == [('huycq@uit.edu.vn', 'A second paper by Huy'), ('thindv@uit.edu.vn', 'A study of realistic video retrieval'),
                                                      ('huycq@uit.edu.vn', 'A study of realistic video retrieval')]
    assert results[0] == ['2026-09-03', 'huycq@uit.edu.vn', 'Paper', 'A second paper by Huy', 'Accepted', 'Co-author', 'Huy Che', 'MAPR 2026', 'Scopus', 'C-Unranked']
    assert any(row[1] == 'thindv@uit.edu.vn' and row[3] == 'Chuẩn bị seminar' for row in data['months']['2026-09']['plans'])
    assert data['months']['2026-10']['results'] == []
    assert [row[1] for row in data['all']] == ['huycq@uit.edu.vn', 'thindv@uit.edu.vn', 'huycq@uit.edu.vn'] and len(data['all'][0]) == 9
    assert data['headers']['all'][-1] == 'Ranking' and data['headers']['results'][-2:] == ['Index', 'Ranking']


def test_version_only_changes_with_the_data(client, sheet):
    seed()
    first = client.get('/api/sheet-export', headers=AUTH).json()
    again = client.get('/api/sheet-export?known=' + first['version'], headers=AUTH).json()
    assert again == {'version': first['version'], 'unchanged': True}
    login(client)
    from test_monthly_inline import seed_draft
    seed_draft(client, 'Việc mới (Đặng Văn Thìn)', 'Kế hoạch mới (Đặng Văn Thìn)')
    client.post('/api/logout', headers=ORIGIN)
    changed = client.get('/api/sheet-export?known=' + first['version'], headers=AUTH).json()
    assert changed['unchanged'] is False and changed['version'] != first['version']
    assert any(row[3] == 'Kế hoạch mới' for row in changed['months']['2026-09']['plans'])


def test_pause_policy_and_extra_types_are_respected(client, sheet, monkeypatch):
    seed()
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{"7": {"from": "2026-09", "until": null}}')
    emails = [row[1] for row in client.get('/api/sheet-export', headers=AUTH).json()['months']['2026-09']['results']]
    assert 'huycq@uit.edu.vn' not in emails and 'thindv@uit.edu.vn' in emails


def test_sync_button_needs_admin_and_a_valid_webhook(client, sheet, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    assert client.get('/api/sheet-sync').status_code == 401
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/sheet-sync').status_code == 403
    assert client.post('/api/sheet-sync', headers=ORIGIN).status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    login(client)
    monkeypatch.delenv('SHEET_SYNC_WEBHOOK_URL', raising=False)
    assert client.get('/api/sheet-sync').json() == {'enabled': True, 'webhook': False, 'sheetUrl': None}
    assert client.post('/api/sheet-sync', headers=ORIGIN).status_code == 404
    monkeypatch.setenv('SHEET_SYNC_WEBHOOK_URL', 'https://evil.test/exec')
    assert client.post('/api/sheet-sync', headers=ORIGIN).status_code == 422
    import sheet_export
    monkeypatch.setenv('SHEET_SYNC_WEBHOOK_URL', 'https://script.google.com/macros/s/AKfycbTEST/exec')
    seen = {}

    class Fake:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b'{"ok": true, "updated": ["092026"], "skipped": []}'

    def fake_urlopen(request, timeout):
        seen['url'], seen['body'] = request.full_url, request.data
        return Fake()
    monkeypatch.setattr(sheet_export.urllib.request, 'urlopen', fake_urlopen)
    r = client.post('/api/sheet-sync', headers=ORIGIN)
    assert r.status_code == 200 and r.json()['updated'] == ['092026']
    assert seen['url'].endswith('/exec') and b'sheet-secret' in seen['body']
    class Failing(Fake):
        def read(self):
            return b'{"ok": false, "error": "App tra ve 401"}'
    monkeypatch.setattr(sheet_export.urllib.request, 'urlopen', lambda request, timeout: Failing())
    r = client.post('/api/sheet-sync', headers=ORIGIN)
    assert r.status_code == 502 and 'App tra ve 401' in r.json()['error']


def monthly_report(report_id, member, day, done):
    from test_monthly import paper
    import store
    row = paper(id=report_id, type='Báo cáo tháng', title='Báo cáo tháng', memberId=member, memberIds=[member], date=day, authors='',
                venue='', ranking='', index=None, monthlyTasks={'done': done, 'planned': []})
    with store.mutation() as conn:
        conn.execute(store.insert(store.reports).values(id=report_id, mailbox=store.mailbox(), payload=row))


def test_done_lines_are_filed_by_their_own_date_with_a_type(client, sheet, monkeypatch):
    monthly_report('mr-thua', 4, '2026-09-28', [
        {'date': '2026-09-05', 'content': 'báo cáo ở MAPR và được giải Best Paper Award'},
        {'date': '13-14/09/2026', 'content': 'Seminar: Robotics'},
        {'date': '', 'content': 'Việc không có ngày'},
        {'date': '1-30/08/2026', 'content': 'Việc của tháng 8'},
        {'date': '2026-09-07', 'content': 'resubmit một bài báo Scopus'},
        {'date': '2026-09-09', 'content': 'Thực hiện đề tài nghiên cứu'},
        {'date': '2026-09-10', 'content': 'Tham dự hội nghị MAPR'},
        {'date': '2026-10-02', 'content': 'Việc của tháng 10'},
        {'date': '', 'content': 'Nguyễn Ngọc Thừa'}])
    monthly_report('mr-thua-again', 4, '2026-09-29', [{'date': '2026-09-07', 'content': 'Resubmit một bài báo Scopus.'}])  # repeated in the next report
    monthly_report('mr-huy', 7, '2026-09-28', [{'date': '2026-09-08', 'content': 'Việc của anh Huy'}])
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{"7": {"from": "2026-09", "until": null}}')
    data = client.get('/api/sheet-export', headers=AUTH).json()
    sept = {row[3]: row for row in data['months']['2026-09']['results']}
    assert set(sept) == {'resubmit một bài báo Scopus', 'Seminar: Robotics', 'Thực hiện đề tài nghiên cứu', 'báo cáo ở MAPR và được giải Best Paper Award', 'Tham dự hội nghị MAPR'}
    assert sept['resubmit một bài báo Scopus'] == ['2026-09-07', 'thuann@uit.edu.vn', 'Paper', 'resubmit một bài báo Scopus', '', '', '', '', 'Scopus', '']
    assert sept['Seminar: Robotics'][:3] == ['2026-09-13', 'thuann@uit.edu.vn', 'Seminar']        # a range counts from its first day
    assert sept['báo cáo ở MAPR và được giải Best Paper Award'][2] == 'Giải thưởng'
    assert sept['Thực hiện đề tài nghiên cứu'][2] == 'Đề tài' and sept['Tham dự hội nghị MAPR'][2] == 'Khác'
    assert [row[3] for row in data['months']['2026-10']['results']] == ['Việc của tháng 10']      # filed under its own month
    dates = [row[0] for row in data['months']['2026-09']['results']]
    assert dates == sorted(dates)
    # ALL keeps only Paper, Đề tài and NCS rows
    kinds = {row[2] for row in data['all']}
    assert kinds <= {'Paper', 'Đề tài', 'NCS'}
    assert any(row[3] == 'Thực hiện đề tài nghiên cứu' for row in data['all']) and not any(row[3] == 'Seminar: Robotics' for row in data['all'])
    everything = [row[3] for month in data['months'].values() for row in month['results']]
    assert 'Việc không có ngày' not in everything and 'Việc của tháng 8' not in everything and 'Nguyễn Ngọc Thừa' not in everything
    assert 'Việc của anh Huy' not in everything                                                      # paused member


def test_every_credited_member_gets_a_row_and_a_work_is_never_listed_twice(client, sheet):
    from test_monthly import paper
    import store
    title = 'Shared work by the lab'
    reports = [
        # Nga forwarded it as first author and credits Tiệp and Tài; memberId of the second report is unknown (forwarded by someone else)
        paper(id='a-nga', memberId=11, memberIds=[1, 10, 11], date='2026-09-05', title=title, role='First author', venue='MAPR 2026', status='Accepted'),
        paper(id='b-tai', memberId=10, memberIds=[1, 10], date='2026-09-06', title=title + '.', role='Co-author', venue='MAPR2026', status='Accepted'),
        paper(id='c-none', memberId=None, memberIds=[1, 12], date='2026-09-07', title='Forwarded without a known sender', role='First author', status='Accepted'),
    ]
    with store.mutation() as conn:
        for row in reports:
            conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))
    rows = client.get('/api/sheet-export', headers=AUTH).json()['months']['2026-09']['results']
    by = {(row[1].split('@')[0], row[3].rstrip('.')): row for row in rows}
    assert [row[3] for row in rows].count(title) + [row[3] for row in rows].count(title + '.') == 3  # tiepnv, taidvt, ngaptb once each
    assert by[('ngaptb', title)][5] == 'First author' and by[('ngaptb', title)][7] == 'MAPR 2026'        # own report of the work
    assert by[('taidvt', title)][5] == 'Co-author' and by[('tiepnv', title)][5] == 'Co-author'
    assert by[('tiepnv', title)][0] == '2026-09-05'                                                       # the earliest report, not Tài's later one
    assert {row[1].split('@')[0] for row in rows if row[3] == 'Forwarded without a known sender'} == {'tiepnv', 'anhndt'}
    assert all(row[1] for row in rows) and all(row[5] == 'Co-author' for row in rows if row[3] == 'Forwarded without a known sender')


def test_unresolved_records_are_listed_with_their_status(client, sheet, monkeypatch):
    from test_monthly import paper
    import store
    unclear = dict(type='Paper', memberId=None, memberIds=[], status='Chưa rõ', role='', authors='', venue='', ranking='', index=None)
    rows = [
        paper(id='u-vu', date='2026-09-05', title='Fwd: [MAPR 2026] Notification for paper #252', sender='"Vũ, Nguyễn Đức" <vund@uit.edu.vn>', **unclear),
        paper(id='u-vu-again', date='2026-09-06', title='Fwd: [MAPR 2026] Notification for paper #252', sender='"Vũ, Nguyễn Đức" <vund@uit.edu.vn>', **unclear),
        paper(id='u-student', date='2026-09-07', title='Fwd: [MAPR 2026] Notification for paper #208', sender='"Sinh viên" <20000000@gm.uit.edu.vn>', **unclear),
        paper(id='u-huy', date='2026-09-08', title='Fwd: [MAPR 2026] Notification for paper #141', sender='huycq@uit.edu.vn', **unclear),
        paper(id='accepted', date='2026-09-09', title='A known paper', memberId=4, memberIds=[4], status='Accepted'),
    ]
    with store.mutation() as conn:
        for row in rows:
            conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{"7": {"from": "2026-09", "until": null}}')
    results = client.get('/api/sheet-export', headers=AUTH).json()['months']['2026-09']['results']
    by_title = {row[3]: row for row in results}
    assert by_title['Fwd: [MAPR 2026] Notification for paper #252'][1:5] == ['vund@uit.edu.vn', 'Paper', 'Fwd: [MAPR 2026] Notification for paper #252', 'Chưa rõ']
    assert [row[3] for row in results].count('Fwd: [MAPR 2026] Notification for paper #252') == 1   # forwarded twice, listed once
    assert by_title['Fwd: [MAPR 2026] Notification for paper #208'][1] == ''                       # sender is not a lab member
    assert 'Fwd: [MAPR 2026] Notification for paper #141' not in by_title                           # sender is paused (huycq)
    assert by_title['A known paper'][4] == 'Accepted'                                               # Accepted rows are unaffected
