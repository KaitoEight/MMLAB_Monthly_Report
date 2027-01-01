from urllib.parse import parse_qs, urlsplit
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in
from test_monthly_inline import seed_draft

FORM = 'https://docs.google.com/forms/d/e/1FAIpQLSfTEST/viewform'


def fields(response):
    return {f['key']: f['value'] for f in response.json()['fields']}


def test_values_without_configured_entries_are_copy_only(client, monkeypatch):
    monkeypatch.delenv('SCHOOL_FORM_ENTRIES_JSON', raising=False)
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM + '?edit2=secret-response-token')
    login(client)
    seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)')
    r = client.get('/api/monthly/2026-09/school-form')
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['formUrl'] == FORM and 'edit2' not in r.text  # response-edit token is never reused
    assert body['prefillUrl'] is None
    values = fields(r)
    assert values['month'] == '10/2026' and values['unitCode'] == '6' and values['unit'] == 'Phòng Thí nghiệm Truyền thông Đa phương tiện'
    assert values['a1'] == values['a2'] and all(line.startswith('* ') for line in values['a1'].splitlines())
    assert list(values) == ['month', 'unit', 'unitCode', 'a1', 'a2', 'b1', 'b2', 'recommendations']


def test_prefill_link_uses_configured_entry_ids(client, monkeypatch):
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.setenv('SCHOOL_FORM_ENTRIES_JSON', '{"month":"entry.111","unit":"entry.222","unitCode":"entry.333","a1":"entry.444"}')
    login(client)
    seed_draft(client, 'Việc một (Chế Quang Huy)')
    link = client.get('/api/monthly/2026-09/school-form').json()['prefillUrl']
    query = parse_qs(urlsplit(link).query)
    assert link.startswith(FORM + '?usp=pp_url&')
    assert query['entry.111'] == ['10/2026'] and query['entry.333'] == ['6']
    assert 'entry.555' not in query  # fields without an entry id are left out


def test_bad_config_and_permissions(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    monkeypatch.setenv('SCHOOL_FORM_URL', 'https://evil.test/forms')
    login(client)
    assert client.get('/api/monthly/2026-09/school-form').status_code == 422
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.setenv('SCHOOL_FORM_ENTRIES_JSON', '{"a1":"javascript:alert(1)"}')
    assert client.get('/api/monthly/2026-09/school-form').status_code == 422
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/monthly/2026-09/school-form').status_code == 403


def test_demo_form_is_separate_from_the_school_form(client, monkeypatch):
    demo_url = 'https://docs.google.com/forms/d/e/1FAIpQLSfDEMO/viewform'
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.setenv('SCHOOL_FORM_ENTRIES_JSON', '{"month":"entry.444"}')
    monkeypatch.delenv('SCHOOL_FORM_DEMO_URL', raising=False)
    login(client)
    seed_draft(client, 'Việc một (Chế Quang Huy)')
    assert client.get('/api/monthly/2026-09/school-form').json()['demoAvailable'] is False
    assert client.get('/api/monthly/2026-09/school-form?demo=true').status_code == 422  # never falls back to the real form
    monkeypatch.setenv('SCHOOL_FORM_DEMO_URL', demo_url + '?edit2=token')
    monkeypatch.setenv('SCHOOL_FORM_DEMO_ENTRIES_JSON', '{"month":"entry.999"}')
    real = client.get('/api/monthly/2026-09/school-form').json()
    demo = client.get('/api/monthly/2026-09/school-form?demo=true').json()
    assert real['demoAvailable'] and not real['demo'] and real['prefillUrl'].startswith(FORM) and 'entry.444=' in real['prefillUrl']
    assert demo['demo'] and demo['prefillUrl'].startswith(demo_url + '?') and 'entry.999=' in demo['prefillUrl'] and 'edit2' not in demo['prefillUrl']


def test_a_link_that_is_too_long_drops_the_longest_answers_and_says_which(client, monkeypatch):
    import school_form_link
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.setenv('SCHOOL_FORM_ENTRIES_JSON', '{"month":"entry.1","unit":"entry.2","unitCode":"entry.3","a1":"entry.4","a2":"entry.5","b1":"entry.6","b2":"entry.7"}')
    monkeypatch.setattr(school_form_link, 'MAX_URL', 600)
    login(client)
    seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)')
    body = client.get('/api/monthly/2026-09/school-form').json()
    assert body['prefillUrl'] is None or len(body['prefillUrl']) <= 600
    monkeypatch.setattr(school_form_link, 'MAX_URL', 7000)
    full = client.get('/api/monthly/2026-09/school-form').json()
    assert full['omitted'] == [] and 'entry.4=' in full['prefillUrl']
    short = len(full['prefillUrl']) - 1
    monkeypatch.setattr(school_form_link, 'MAX_URL', short)                  # one character too many for everything
    body = client.get('/api/monthly/2026-09/school-form').json()
    query = parse_qs(urlsplit(body['prefillUrl']).query)
    assert len(body['prefillUrl']) <= short and len(body['omitted']) >= 1
    assert query['entry.1'] == ['10/2026'] and query['entry.3'] == ['6']     # the short answers stay
    assert not body['tooLong']


def configure(monkeypatch):
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.setenv('SCHOOL_FORM_ENTRIES_JSON', '{"month":"entry.1","unit":"entry.2","unitCode":"entry.3","a1":"entry.4","a2":"entry.5"}')


def clear_history():
    import school_form_link
    import store
    with store.mutation() as conn:
        conn.execute(school_form_link.history.delete())


def test_every_opening_of_the_form_is_recorded_for_root(client, monkeypatch):
    configure(monkeypatch)
    clear_history()
    login(client)
    seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)')
    first = client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    assert first.status_code == 200 and first.json()['prefillUrl'].startswith(FORM + '?usp=pp_url&')     # same answer as the read
    client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    rows = client.get('/api/monthly/2026-09/school-form/history').json()['history']
    assert len(rows) == 2 and rows[0]['id'] > rows[1]['id']                                              # newest first
    row = rows[0]
    assert row['period'] == '2026-09' and row['openedBy'] == 'admin' and row['formUrl'] == FORM and row['omitted'] == []
    assert row['openedAt'].endswith('+07:00') and len(row['contentHash']) == 12 and rows[0]['contentHash'] == rows[1]['contentHash']
    answers = {f['key']: f['value'] for f in row['fields']}
    assert answers['month'] == '10/2026' and answers['unitCode'] == '6' and answers['a1'].startswith('* ')   # exactly what the form received
    assert client.get('/api/monthly/2026-10/school-form/history').json()['history'] == []                 # kept per month
    seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)\nKPI bài báo: Paper Y — MAPR; Scopus; C-Unranked (Chế Quang Huy)')  # one more paper: other counts, other fingerprint
    client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    latest = client.get('/api/monthly/2026-09/school-form/history').json()['history']
    assert len(latest) == 3 and latest[0]['contentHash'] != latest[1]['contentHash']


def test_only_root_reads_the_record_and_only_staff_open_the_form(client, monkeypatch):
    configure(monkeypatch)
    clear_history()
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN).status_code == 403
    assert client.get('/api/monthly/2026-09/school-form/history').status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'tiepnv', 'member-pass').status_code == 200                                  # an admin opens it ...
    assert client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN).status_code == 200
    assert client.get('/api/monthly/2026-09/school-form/history').status_code == 403                      # ... and cannot read the record
    client.post('/api/logout', headers=ORIGIN)
    login(client)
    rows = client.get('/api/monthly/2026-09/school-form/history').json()['history']
    assert len(rows) == 1 and rows[0]['openedBy'] == 'tiepnv'
    assert client.get('/api/monthly/not-a-month/school-form/history').status_code == 422


def test_nothing_is_recorded_when_the_form_could_not_be_filled_in_and_a_failed_record_never_blocks(client, monkeypatch):
    import school_form_link
    clear_history()
    login(client)
    monkeypatch.setenv('SCHOOL_FORM_URL', FORM)
    monkeypatch.delenv('SCHOOL_FORM_ENTRIES_JSON', raising=False)                                         # no question ids: no prefilled link
    assert client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN).json()['prefillUrl'] is None
    assert client.get('/api/monthly/2026-09/school-form/history').json()['history'] == []
    configure(monkeypatch)
    def broken(*args):
        raise RuntimeError('database is down')
    monkeypatch.setattr(school_form_link, 'record_open', broken)
    r = client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    assert r.status_code == 200 and r.json()['prefillUrl']                                                # the school still gets its form
    assert client.post('/api/monthly/2026-9/school-form/open', headers=ORIGIN).status_code == 422


def test_admins_see_when_each_month_was_last_opened(client, monkeypatch):
    configure(monkeypatch)
    clear_history()
    login(client)
    assert client.get('/api/monthly/school-forms').json() == {'opened': {}}
    seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)')
    client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    client.post('/api/monthly/2026-09/school-form/open', headers=ORIGIN)
    opened = client.get('/api/monthly/school-forms').json()['opened']
    rows = client.get('/api/monthly/2026-09/school-form/history').json()['history']
    assert list(opened) == ['2026-09'] and opened['2026-09'] == rows[0]['openedAt']                      # the latest opening only
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'tiepnv', 'member-pass').status_code == 200
    assert client.get('/api/monthly/school-forms').json()['opened'] == opened                            # thầy Tiệp sees it
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/monthly/school-forms').status_code == 403
