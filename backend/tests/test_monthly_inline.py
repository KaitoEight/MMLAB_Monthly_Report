from test_api import client, login
from test_member_accounts import ORIGIN
import monthly_service
import store


def seed_draft(client, a1, b1=''):
    d = client.get('/api/monthly/2026-09').json()
    r = client.put('/api/monthly/2026-09', headers=ORIGIN, json={
        'revision': d['revision'], 'strategyLabel': d['strategyLabel'], 'signatory': d['signatory'],
        'sections': {'a1': a1, 'b1': b1}})
    assert r.status_code == 200, r.text
    return r.json()


def edit(client, revision, **body):
    return client.post('/api/monthly/2026-09/line', headers=ORIGIN, json={'revision': revision, **body})


def member(client, mid):
    return next(m for m in client.get('/api/monthly/2026-09/preview').json()['discussion'] if m['id'] == mid)


def test_replace_delete_and_add_write_back_to_source(client):
    login(client)
    d = seed_draft(client, 'Viết bài A (Thìn Đặng Văn)\n• Họp nhóm (Thìn Đặng Văn, Huy Che)\nViệc chung', 'Kế hoạch X (Huy Che)')
    r = edit(client, d['revision'], op='replace', phase='done', memberId=2, old='Viết bài A', new='  Viết bài A   v2 ')
    assert r.status_code == 200, r.text
    assert r.json()['sections']['a1'].splitlines()[0] == 'Viết bài A v2 (Thìn Đặng Văn)'
    assert member(client, 2)['done'][0] == 'Viết bài A v2'
    # shared line: deleting under one member leaves it for the other
    rev = r.json()['revision']
    r = edit(client, rev, op='replace', phase='done', memberId=2, old='Họp nhóm', new='')
    assert r.status_code == 200, r.text
    assert 'Họp nhóm' not in member(client, 2)['done'] and 'Họp nhóm' in member(client, 7)['done']
    assert r.json()['sections']['a1'].splitlines()[1] == '• Họp nhóm (Chế Quang Huy)'
    # unowned line lives under the "common" card (memberId null)
    r = edit(client, r.json()['revision'], op='replace', phase='done', memberId=None, old='Việc chung', new='Việc chung mới')
    assert r.json()['sections']['a1'].splitlines()[-1] == 'Việc chung mới'
    r = edit(client, r.json()['revision'], op='add', phase='planned', memberId=2, new='Chuẩn bị seminar')
    assert r.status_code == 200 and 'Chuẩn bị seminar (Đặng Văn Thìn)' in r.json()['sections']['b1']
    assert 'Chuẩn bị seminar' in member(client, 2)['planned']


def test_stale_revision_missing_line_and_permissions(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    login(client)
    d = seed_draft(client, 'Việc một (Thìn Đặng Văn)')
    assert edit(client, d['revision'] + 5, op='replace', phase='done', memberId=2, old='Việc một', new='x').status_code == 409
    assert edit(client, d['revision'], op='replace', phase='done', memberId=2, old='Không có', new='x').status_code == 409
    assert edit(client, d['revision'], op='add', phase='done', memberId=99, new='x').status_code == 422
    assert edit(client, d['revision'], op='add', phase='done', memberId=2, new=' ').status_code == 422
    client.post('/api/logout', headers=ORIGIN)
    from test_member_accounts import sign_in
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/monthly/2026-09/preview').status_code == 200  # members may view the preview
    assert edit(client, d['revision'], op='add', phase='done', memberId=2, new='x').status_code == 403
    assert client.put('/api/monthly/2026-09/school-lines', headers=ORIGIN, json={
        'revision': d['revision'], 'phase': 'a', 'lines': ['x']}).status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    assert edit(client, d['revision'], op='add', phase='done', memberId=2, new='x').status_code == 401


def test_school_hand_edit_persists_drifts_and_restores(client):
    login(client)
    d = seed_draft(client, 'KPI bài báo: Paper X — MAPR; Scopus; C-Unranked (Chế Quang Huy)')
    school = client.get('/api/monthly/2026-09/preview').json()['school']
    assert school['a1'] == school['a2']
    lines = school['a1'].splitlines() or ['']
    r = client.put('/api/monthly/2026-09/school-lines', headers=ORIGIN, json={
        'revision': d['revision'], 'phase': 'a', 'lines': [lines[0] + ' (đã chỉnh)', '', 'Dòng thêm']})
    assert r.status_code == 200, r.text
    view = client.get('/api/monthly/2026-09/preview').json()
    assert view['school']['a1'] == view['school']['a2'] == lines[0] + ' (đã chỉnh)\nDòng thêm'
    assert view['schoolEdit'] == {'a': {'drift': False}}
    docx = client.get('/api/monthly/2026-09/school.docx')
    assert docx.status_code == 200
    # survives a source-driven draft rebuild and a normal save
    d = client.get('/api/monthly/2026-09').json()
    assert d['schoolEdit']['a']['lines'][-1] == 'Dòng thêm'
    saved = client.put('/api/monthly/2026-09', headers=ORIGIN, json={
        'revision': d['revision'], 'strategyLabel': d['strategyLabel'], 'signatory': d['signatory'],
        'sections': {'a1': d['sections']['a1'] + '\nThêm (Huy Che)', 'b1': d['sections']['b1']}}).json()
    assert saved['schoolEdit']['a']['lines'][-1] == 'Dòng thêm'
    assert client.put('/api/monthly/2026-09/school-lines', headers=ORIGIN, json={
        'revision': saved['revision'] - 1, 'phase': 'a', 'lines': None}).status_code == 409
    r = client.put('/api/monthly/2026-09/school-lines', headers=ORIGIN, json={
        'revision': saved['revision'], 'phase': 'a', 'lines': None})
    assert r.status_code == 200 and not r.json()['schoolEdit']
    assert client.get('/api/monthly/2026-09/preview').json()['school']['a1'] == school['a1']
