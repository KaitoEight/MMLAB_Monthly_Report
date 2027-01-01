"""The NCS page: each NCS keeps their own row (start date, their steps, done / in progress / not done); admins keep everyone's."""
import pytest
from sqlalchemy import text
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in
import ncs_progress
import store


@pytest.fixture
def accounts(client, monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    monkeypatch.delenv('NCS_EXCLUDED', raising=False)
    def clean():
        with store.mutation() as conn:
            conn.execute(ncs_progress.records.delete())
            conn.exec_driver_sql('DROP TABLE IF EXISTS ncs_progress')
    clean()
    def as_user(name):
        client.post('/api/logout', headers=ORIGIN)
        assert sign_in(client, name, 'member-pass').status_code == 200
    def as_root():
        client.post('/api/logout', headers=ORIGIN); login(client)
    yield type('A', (), {'root': staticmethod(as_root), 'admin': staticmethod(lambda: as_user('tiepnv')),
                         'member': staticmethod(lambda name='thindv': as_user(name))})
    clean()


def mine(client, member_id):
    return next(r for r in client.get('/api/ncs').json()['rows'] if r['memberId'] == member_id)


def put(client, member_id, revision=None, started_on=None, steps=None):
    if revision is None:
        revision = mine(client, member_id)['revision']
    return client.put(f'/api/ncs/{member_id}', headers=ORIGIN, json={'revision': revision, 'startedOn': started_on, 'steps': steps or {}})


def test_the_ten_steps_and_one_row_per_ncs_without_the_teacher(client, accounts):
    accounts.admin()
    data = client.get('/api/ncs').json()
    assert [s['label'] for s in data['steps']] == [
        'Học phần bổ sung', 'Báo cáo chuyên đề 1', 'Báo cáo chuyên đề 2', 'Báo cáo chuyên đề 3', 'Báo cáo tiểu luận tổng quan',
        'Seminar 1', 'Seminar 2', 'Bảo vệ đơn vị chuyên môn', 'Phản biện kín', 'Bảo vệ cấp trường']
    assert all(set(s) == {'id', 'label'} for s in data['steps'])                                       # no step can be skipped any more
    assert len(data['rows']) == 12 and data['rows'][0]['email'] == 'tiepnv@uit.edu.vn'                  # everyone, the teacher included
    assert all(r['startedOn'] is None and r['steps'] == {} and 'courses' not in r and r['percent'] == 0 and r['revision'] == 0
               and r['editable'] is True for r in data['rows'])
    assert [r['mine'] for r in data['rows']] == [True] + [False] * 11                                  # tiepnv's own row is his


def test_a_member_sees_everyone_with_their_own_row_first_and_edits_only_theirs(client, accounts):
    accounts.member('thindv')
    rows = client.get('/api/ncs').json()['rows']
    assert len(rows) == 12 and rows[0]['email'] == 'thindv@uit.edu.vn'                                 # their own row on top
    assert rows[0]['mine'] is True and rows[0]['editable'] is True
    assert all(r['mine'] is False and r['editable'] is False for r in rows[1:])                        # the others are read only
    assert [r['memberId'] for r in rows[1:]] == sorted(r['memberId'] for r in rows[1:])               # in the lab's order
    saved = put(client, 2, started_on='2023-09-01', steps={'chuyen-de-1': 'done', 'chuyen-de-2': 'doing'})
    assert saved.status_code == 200, saved.text
    assert saved.json()['updatedBy'] == 'thindv' and saved.json()['editable'] is True
    assert put(client, 3, revision=0).status_code == 403                                           # not someone else's row
    assert put(client, 1, revision=0).status_code == 403                                           # nor the teacher's
    accounts.admin()
    assert client.get('/api/ncs').json()['rows'][0]['email'] == 'tiepnv@uit.edu.vn'                   # the teacher's own row on top for him
    client.post('/api/logout', headers=ORIGIN)
    assert client.get('/api/ncs').status_code == 401
    assert client.put('/api/ncs/2', headers=ORIGIN, json={'revision': 1}).status_code == 401


def test_the_start_date_and_the_states_are_kept(client, accounts):
    accounts.member('danhnt')
    steps = {'hoc-phan-bo-sung': 'done', 'chuyen-de-1': 'done', 'chuyen-de-2': 'done', 'chuyen-de-3': 'doing'}
    row = put(client, 6, started_on='2024-03-15', steps=steps).json()
    assert (row['startedOn'], row['steps'], row['finished'], row['percent'], row['revision']) == ('2024-03-15', steps, 3, 30, 1)
    assert list(row['steps']) == ['hoc-phan-bo-sung', 'chuyen-de-1', 'chuyen-de-2', 'chuyen-de-3']   # kept in the order of the doctorate
    row = put(client, 6, started_on='2024-03-15', steps={'hoc-phan-bo-sung': 'done'}).json()          # "chưa hoàn thành" = not listed
    assert row['revision'] == 2 and row['finished'] == 1 and row['steps'] == {'hoc-phan-bo-sung': 'done'}
    accounts.admin()                                                                                 # an admin reads the same record
    seen = mine(client, 6)
    assert seen['startedOn'] == '2024-03-15' and seen['updatedBy'] == 'danhnt'
    other = mine(client, 2)
    assert other['steps'] == {} and other['revision'] == 0                                           # nobody else's row changed


def test_admin_and_root_edit_anyones_row(client, accounts):
    accounts.admin()
    assert put(client, 5, steps={'chuyen-de-1': 'done'}).json()['updatedBy'] == 'tiepnv'
    accounts.root()
    assert put(client, 5, steps={'chuyen-de-1': 'done', 'chuyen-de-2': 'doing'}).json()['updatedBy'] == 'admin'
    accounts.member('tuanld')
    assert mine(client, 5)['steps'] == {'chuyen-de-1': 'done', 'chuyen-de-2': 'doing'}               # the owner sees what an admin entered


def test_two_editors_cannot_overwrite_each_other(client, accounts):
    accounts.member('thuann')
    assert put(client, 4, revision=0, steps={'chuyen-de-1': 'doing'}).status_code == 200
    stale = put(client, 4, revision=0, steps={'chuyen-de-1': 'done'})                                 # the admin's page was loaded before
    assert stale.status_code == 409 and 'Tải lại' in stale.json()['error']
    assert mine(client, 4)['steps'] == {'chuyen-de-1': 'doing'}


def test_bad_input_is_refused_and_nothing_is_saved(client, accounts):
    accounts.member('thindv')
    bad = [dict(steps={'hoc-phan-bo-sung': 'skipped'}), dict(steps={'chuyen-de-1': 'skipped'}),            # skipping is gone
           dict(steps={'khong-co': 'done'}), dict(started_on='2023-13-45'), dict(started_on='1980-01-01'), dict(started_on='2999-01-01')]
    for kwargs in bad:
        assert put(client, 2, **kwargs).status_code == 422, kwargs
    for body in ({'revision': 0, 'steps': {'chuyen-de-1': 'finished'}}, {'revision': -1}, {'steps': {}}, {'revision': 0, 'x': 1},
                 {'revision': 0, 'courses': [{'name': 'a'}]},                                          # the courses are gone too
                 {'revision': 0, 'startedOn': 20230901}):
        assert client.put('/api/ncs/2', headers=ORIGIN, json=body).status_code == 422, body
    assert put(client, 99, revision=0).status_code in (403, 404)
    accounts.admin()
    assert put(client, 99, revision=0).status_code == 404                                                     # a stranger
    assert mine(client, 2)['revision'] == 0


def test_who_counts_as_ncs_can_be_set_in_the_environment(client, accounts, monkeypatch):
    accounts.admin()
    monkeypatch.setenv('NCS_EXCLUDED', 'tiepnv,thindv')
    assert len(client.get('/api/ncs').json()['rows']) == 10
    monkeypatch.setenv('NCS_EXCLUDED', 'thindv')
    assert len(client.get('/api/ncs').json()['rows']) == 11
    assert put(client, 2, revision=0).status_code == 404


def test_rows_of_the_first_version_are_carried_over_once(client, accounts):
    with store.mutation() as conn:
        conn.exec_driver_sql('CREATE TABLE ncs_progress (member_id INTEGER PRIMARY KEY, current INTEGER, skipped JSON NOT NULL, '
                             'updated_by VARCHAR NOT NULL, updated_at VARCHAR NOT NULL)')
        conn.exec_driver_sql("INSERT INTO ncs_progress VALUES (2, 3, '[\"hoc-phan-bo-sung\"]', 'tiepnv', '2026-10-06T10:00:00+07:00')")
        conn.exec_driver_sql("INSERT INTO ncs_progress VALUES (3, 10, '[]', 'tiepnv', '2026-10-06T10:01:00+07:00')")
        conn.exec_driver_sql("INSERT INTO ncs_progress VALUES (4, NULL, '[]', 'tiepnv', '2026-10-06T10:02:00+07:00')")
    assert ncs_progress.migrate_old() == 3
    assert ncs_progress.migrate_old() == 0                                                            # nothing is moved twice
    accounts.admin()
    a, b, c = mine(client, 2), mine(client, 3), mine(client, 4)
    assert a['steps'] == {'chuyen-de-1': 'done', 'chuyen-de-2': 'done', 'chuyen-de-3': 'doing'}
    assert 'hoc-phan-bo-sung' not in [step['id'] for step in a['pipeline']] and a['total'] == 9                 # skipped = not their step
    assert b['steps'] == {step_id: 'done' for step_id in ncs_progress.STEP_IDS} and b['percent'] == 100
    assert c['steps'] == {} and a['updatedBy'] == 'tiepnv' and a['revision'] == 1


def pput(client, member_id, pipeline, steps=None, revision=None):
    if revision is None:
        revision = mine(client, member_id)['revision']
    return client.put(f'/api/ncs/{member_id}', headers=ORIGIN, json={
        'revision': revision, 'startedOn': None, 'steps': steps or {}, 'pipeline': pipeline})


def ids(row):
    return [s['id'] for s in row['pipeline']]


def test_each_ncs_shapes_their_own_steps(client, accounts):
    accounts.member('thindv')
    default = mine(client, 2)
    assert ids(default) == ncs_progress.STEP_IDS and default['total'] == 10
    # no chuyên đề 3, seminar 2 before seminar 1, one step of their own at the end
    pipeline = [{'id': i} for i in ncs_progress.STEP_IDS if i != 'chuyen-de-3']
    pipeline[5], pipeline[4] = pipeline[4], pipeline[5]
    pipeline.append({'id': 'custom-abcd1234', 'label': '  Báo cáo tiến độ giữa kỳ '})
    row = pput(client, 2, pipeline, steps={'chuyen-de-1': 'done', 'chuyen-de-3': 'done', 'custom-abcd1234': 'doing'}).json()
    assert ids(row) == [p['id'] for p in pipeline] and 'chuyen-de-3' not in ids(row)
    assert row['pipeline'][-1] == {'id': 'custom-abcd1234', 'label': 'Báo cáo tiến độ giữa kỳ'}
    assert row['pipeline'][1]['label'] == 'Báo cáo chuyên đề 1'                                           # usual steps keep their name
    assert row['steps'] == {'chuyen-de-1': 'done', 'custom-abcd1234': 'doing'}                            # a removed step loses its state
    assert (row['finished'], row['total'], row['percent']) == (1, 10, 10)                                   # out of their own ten steps
    accounts.admin()
    assert ids(mine(client, 2)) == [p['id'] for p in pipeline] and ids(mine(client, 3)) == ncs_progress.STEP_IDS   # only theirs changed


def test_a_save_without_steps_keeps_the_list_and_the_usual_list_restores_it(client, accounts):
    accounts.member('thindv')
    short = [{'id': 'chuyen-de-1'}, {'id': 'chuyen-de-2'}]
    pput(client, 2, short)
    row = put(client, 2, started_on='2023-09-01', steps={'chuyen-de-2': 'doing'}).json()                     # no "pipeline" in the request
    assert ids(row) == ['chuyen-de-1', 'chuyen-de-2'] and row['total'] == 2 and row['startedOn'] == '2023-09-01'
    row = pput(client, 2, [{'id': i} for i in ncs_progress.STEP_IDS]).json()                                 # "Khôi phục mặc định"
    assert ids(row) == ncs_progress.STEP_IDS
    with store.engine.connect() as conn:
        stored = conn.execute(ncs_progress.records.select().where(ncs_progress.records.c.member_id == 2)).mappings().one()
    assert stored['pipeline'] is None                                                                        # the usual list is not stored


def test_bad_step_lists_are_refused(client, accounts):
    accounts.member('thindv')
    for pipeline in ([], [{'id': 'chuyen-de-1'}, {'id': 'chuyen-de-1'}], [{'id': 'khong-co'}], [{'id': 'custom-x'}],
                     [{'id': 'custom-abcd1234', 'label': '   '}], [{'id': f'custom-step{i:04d}', 'label': 'x'} for i in range(21)]):
        assert pput(client, 2, pipeline).status_code == 422, pipeline
    assert pput(client, 2, [{'id': 'chuyen-de-1'}], steps={'chuyen-de-1': 'skipped'}).status_code == 422     # no skipping
    assert client.put('/api/ncs/2', headers=ORIGIN, json={'revision': 0, 'pipeline': [{'id': 'chuyen-de-1', 'x': 1}]}).status_code == 422
    assert mine(client, 2)['revision'] == 0


def test_the_column_is_added_to_a_table_created_before_it(client, accounts):
    with store.mutation() as conn:
        conn.exec_driver_sql('ALTER TABLE ncs_records RENAME TO ncs_records_new')
        conn.exec_driver_sql('CREATE TABLE ncs_records (member_id INTEGER PRIMARY KEY, started_on VARCHAR, steps JSON NOT NULL, '
                             'courses JSON NOT NULL, revision INTEGER NOT NULL, updated_by VARCHAR NOT NULL, updated_at VARCHAR NOT NULL)')
        conn.exec_driver_sql("INSERT INTO ncs_records VALUES (2, NULL, '{\"chuyen-de-1\": \"done\"}', '[]', 1, 'thindv', 'x')")
    try:
        ncs_progress.ensure_columns()
        ncs_progress.ensure_columns()                                                                         # twice is harmless
        accounts.admin()
        row = mine(client, 2)
        assert row['steps'] == {'chuyen-de-1': 'done'} and ids(row) == ncs_progress.STEP_IDS
    finally:
        with store.mutation() as conn:
            conn.exec_driver_sql('DROP TABLE ncs_records')
            conn.exec_driver_sql('ALTER TABLE ncs_records_new RENAME TO ncs_records')


def test_papers_are_counted_per_ncs_by_rank_once_per_work(client, accounts):
    from test_monthly import paper
    rows = [paper(id='q1', title='Journal paper one', ranking='Q1', memberIds=[2]),
            paper(id='q1-again', title='Journal Paper One', ranking='Q1', venue='Other spelling', memberIds=[2]),   # same work
            paper(id='astar', title='Top conference', ranking='A*', memberIds=[2, 6]),
            paper(id='cu', title='Workshop', ranking='C-Unranked', memberIds=[2]),
            paper(id='qu', title='Small journal', ranking='Q-Unranked', memberIds=[2]),
            paper(id='none', title='Not ranked yet', ranking='', memberIds=[2]),
            paper(id='b', title='Mid conference', ranking='b', memberIds=[6]),
            paper(id='other', title='Someone else', ranking='Q2', memberIds=[3])]
    with store.mutation() as conn:
        conn.execute(store.reports.delete())
        for r in rows:
            conn.execute(store.insert(store.reports).values(id=r['id'], mailbox=store.mailbox(), payload=r))
    try:
        accounts.admin()
        thin, danh, vu = (mine(client, i)['publications'] for i in (2, 6, 3))
        assert thin['journal'] == {'Q1': 1, 'Q2': 0, 'Q3': 0, 'Q4': 0} and thin['conference'] == {'A*': 1, 'A': 0, 'B': 0, 'C': 0}
        assert (thin['journalUnranked'], thin['conferenceUnranked'], thin['unknown'], thin['total']) == (1, 1, 1, 5)
        assert danh['conference'] == {'A*': 1, 'A': 0, 'B': 1, 'C': 0} and danh['total'] == 2                   # shared paper counts for both
        assert vu['journal']['Q2'] == 1 and mine(client, 4)['publications']['total'] == 0
        accounts.member('thindv')
        assert client.get('/api/ncs').json()['rows'][0]['publications']['total'] == 5                         # a member sees their own
    finally:
        with store.mutation() as conn:
            conn.execute(store.reports.delete())


def test_a_skipped_first_step_becomes_a_step_the_person_does_not_have(client, accounts):
    with store.mutation() as conn:
        conn.execute(ncs_progress.records.insert().values(member_id=2, started_on='2023-09-01', courses=[{'name': 'x'}], pipeline=None,
            steps={'hoc-phan-bo-sung': 'skipped', 'chuyen-de-1': 'done'}, revision=3, updated_by='thindv', updated_at='x'))
        conn.execute(ncs_progress.records.insert().values(member_id=3, started_on=None, courses=[], pipeline=None,
            steps={'chuyen-de-1': 'doing'}, revision=1, updated_by='vund', updated_at='x'))
    assert ncs_progress.drop_skipped() == 1 and ncs_progress.drop_skipped() == 0                      # once, and only where needed
    accounts.admin()
    thin, vu = mine(client, 2), mine(client, 3)
    assert ids(thin) == ncs_progress.STEP_IDS[1:] and thin['steps'] == {'chuyen-de-1': 'done'} and thin['total'] == 9 and thin['revision'] == 4
    assert thin['startedOn'] == '2023-09-01' and ids(vu) == ncs_progress.STEP_IDS and vu['revision'] == 1
