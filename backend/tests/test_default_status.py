"""A report that names no status counts as Accepted, for new mail and for what is already stored."""
from sqlalchemy import select, update
from test_confirmation import workflow, seed, get_link, headers, VALID, ORIGIN
from test_api import login
from test_monthly import paper
from report_cleanup import clean_report, migrate_status, STATUS_POLICY
import intake
import store


def test_no_status_becomes_accepted_and_is_marked():
    r = clean_report(paper(status='Chưa rõ', subject='Fwd: Notification for paper 12'))
    assert r['status'] == 'Accepted' and r['statusAssumed']
    assert {'field': 'status', 'from': 'Chưa rõ', 'to': 'Accepted', 'evidence': 'default'} in r['normalizations']
    assert clean_report(paper(status='', subject='x'))['status'] == 'Accepted'
    assert clean_report(paper(type='Đề tài', status='Chưa rõ', ranking='B', subject='x'))['status'] == 'Accepted'
    assert clean_report(paper(type='NCS', status='Chưa rõ', subject='x'))['status'] == 'Accepted'


def test_a_stated_status_stays_and_is_not_marked():
    r = clean_report(paper(status='Submitted', subject='x'))
    assert r['status'] == 'Submitted' and not r.get('statusAssumed')
    r = clean_report(paper(status='Chưa rõ', subject='Notification of acceptance'))
    assert r['status'] == 'Accepted' and not r.get('statusAssumed')          # the subject really said so


def test_a_subject_that_says_refused_is_not_counted_as_accepted():
    for subject in ('Your paper was rejected', 'Paper is not accepted', 'Submission withdrawn', 'Bài bị từ chối'):
        assert clean_report(paper(status='Chưa rõ', subject=subject))['status'] == 'Chưa rõ', subject


def test_a_monthly_report_has_no_status():
    assert clean_report(paper(type='Báo cáo tháng', status='', monthlyTasks={'done': [], 'planned': []}))['status'] == ''


def test_stored_reports_change_once_and_the_edit_link_keeps_it(workflow):
    seed()
    row, token = get_link()
    report = store.read_reports()[0][0]
    legacy = {k: v for k, v in report.items() if k != 'statusAssumed'}
    legacy['status'] = 'Chưa rõ'
    with store.mutation() as conn:
        conn.execute(store.workflow_settings.delete().where(store.workflow_settings.c.key.like(STATUS_POLICY + '%')))
        conn.execute(update(store.reports).values(payload=legacy))
        conn.execute(update(store.intakes).values(original=legacy))
        conn.execute(store.insert(store.reports).values(id='gone', mailbox=store.mailbox(), payload={**legacy, 'id': 'gone', 'deletedAt': store.now()}))
    migrate_status()
    assert store.read_reports()[0][0]['status'] == 'Accepted' and store.read_reports()[0][0]['statusAssumed']
    with store.engine.connect() as conn:
        rows = {r['id']: r for r in conn.execute(select(store.reports.c.payload)).scalars()}
        assert conn.execute(select(store.intakes.c.original)).scalar_one()['status'] == 'Accepted'
    assert rows['gone']['status'] == 'Accepted'                                # a restored report must not bring the old value back
    assert 'mặc định' in intake.admin_list()[0]['body']                        # the receipt still waiting in the queue
    # Run again after someone changed a report by hand: it does nothing.
    with store.mutation() as conn:
        conn.execute(update(store.reports).where(store.reports.c.id == 'gone').values(payload={**rows['gone'], 'status': 'Chưa rõ'}))
    migrate_status()
    with store.engine.connect() as conn:
        assert conn.execute(select(store.reports.c.payload).where(store.reports.c.id == 'gone')).scalar_one()['status'] == 'Chưa rõ'
    assert workflow.post('/api/paper-confirm', headers=headers(token), json={'fields': VALID, 'revision': 0}).status_code == 200
    assert store.read_reports()[0][0]['status'] == 'Accepted'


def test_saving_a_report_by_hand(workflow):
    seed()
    report = store.read_reports()[0][0]
    login(workflow)
    fields = {k: report.get(k) or '' for k in ('title', 'authors', 'venue', 'role', 'ranking', 'index')}

    def save(status, revision):
        response = workflow.put('/api/reports/' + report['id'], headers={'Origin': ORIGIN},
                                json={'revision': revision, 'type': 'Paper', **fields, 'status': status, 'memberIds': []})
        assert response.status_code == 200, response.text
        return response.json()['report']
    assert (s := save('', 0))['status'] == 'Accepted' and s['statusAssumed']
    assert (s := save('Submitted', 1))['status'] == 'Submitted' and 'statusAssumed' not in s
    assert 'statusAssumed' not in save('Accepted', 2)
