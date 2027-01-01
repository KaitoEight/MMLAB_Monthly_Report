import pytest
from mmlab_pipeline.tasks import is_signature_line, without_signature, without_signature_items, repair_tasks, task_lines
from test_api import client, login
from test_member_accounts import ORIGIN
from test_monthly import paper
import member_policy
import monthly_service
import store


@pytest.fixture
def no_saved_drafts(client):
    # Saved monthly drafts survive between tests; these cases must start from the records alone.
    with store.engine.begin() as db:
        db.execute(monthly_service.drafts.delete())
    yield


@pytest.mark.parametrize('line', ['Nguyễn Ngọc Thừa', '  Nguyễn Ngọc Thừa  ', 'nguyen ngoc thua', 'Thua Nguyen', '* Đặng Văn Thìn',
                                  'Vinh-Tiep Nguyen.', 'Sent from my iPhone', 'Get Outlook for iOS', 'Gửi từ iPhone của tôi'])
def test_a_lone_name_or_mail_footer_is_a_signature(line):
    assert is_signature_line(line)


@pytest.mark.parametrize('line', ['Nguyễn Ngọc Thừa:', 'Nguyễn Ngọc Thừa viết báo cáo', 'Seminar: Robotics', 'Gửi từ trường về', '', '   ',
                                  'Tiếp tục thực hiện nghiên cứu', 'Người ngoài lab'])
def test_tasks_headings_and_unknown_names_are_not_signatures(line):
    assert not is_signature_line(line)


def test_signature_is_dropped_wherever_it_sits_but_dated_rows_and_tasks_stay():
    values = ['Tiếp tục thực hiện nghiên cứu', 'Nguyễn Ngọc Thừa', 'Làm reviewer tại MMM 2027', 'Sent from my iPhone']
    assert [t['content'] for t in repair_tasks(values)] == ['Tiếp tục thực hiện nghiên cứu', 'Làm reviewer tại MMM 2027']
    assert task_lines('Việc một\nThua Nguyen\nViệc hai') == ['Việc một', 'Việc hai']
    kept = without_signature([{'date': '28/09', 'content': 'Nguyễn Ngọc Thừa'}, {'date': '', 'content': 'Nguyễn Ngọc Thừa'}])
    assert kept == [{'date': '28/09', 'content': 'Nguyễn Ngọc Thừa'}]


def test_affiliation_block_after_a_name_is_still_cut():
    lines = ['Việc một', 'Nguyễn Ngọc Thừa', 'University of Information Technology, VNU-HCM', 'thuann@uit.edu.vn']
    assert [t['content'] for t in repair_tasks(lines)] == ['Việc một']


def test_display_cleaning_keeps_everything_else_untouched():
    done = [{'date': '', 'content': 'Việc A'}, {'date': '', 'content': 'Nguyễn Ngọc Thừa'}, {'date': '', 'content': 'Dòng 1\nThua Nguyen'}]
    assert without_signature_items(done) == [{'date': '', 'content': 'Việc A'}, {'date': '', 'content': 'Dòng 1'}]
    assert without_signature_items(['Việc', 'Sent from my iPhone']) == ['Việc']
    assert without_signature_items(None) is None and without_signature_items([]) == []
    untouched = [{'date': '', 'content': 'a\n b'}]
    assert without_signature_items(untouched)[0] is untouched[0]


def monthly(**values):
    return paper(id='m1', type='Báo cáo tháng', title='Báo cáo tháng 09/2026', memberId=4, memberIds=[4], authors='', venue='', ranking='', index=None,
                 monthlyTasks={'done': [{'date': '', 'content': 'Đã làm một'}],
                               'planned': ['Tiếp tục thực hiện nghiên cứu', 'Nguyễn Ngọc Thừa', 'Sent from my iPhone']}, **values)


def test_signature_stays_out_of_dashboard_monthly_report_and_sheet_rows(client, no_saved_drafts, monkeypatch):
    monkeypatch.setenv('SHEET_SYNC_TOKEN', 'sheet-secret')
    monkeypatch.setenv('SHEET_SYNC_FROM', '2026-09')
    monkeypatch.setattr(member_policy, 'current_period', lambda: '2026-09')
    row = monthly()
    with store.mutation() as conn:
        conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))
    login(client)
    listed = next(r for r in client.get('/api/reports').json()['reports'] if r['id'] == 'm1')
    assert listed['monthlyTasks']['planned'] == ['Tiếp tục thực hiện nghiên cứu']       # record detail on the dashboard
    draft = client.get('/api/monthly/2026-09').json()
    assert 'Nguyễn Ngọc Thừa (' not in draft['sections']['b1'] and 'iPhone' not in draft['sections']['b1']
    assert 'Tiếp tục thực hiện nghiên cứu' in draft['sections']['b1']                    # the monthly report page
    preview = client.get('/api/monthly/2026-09/preview').json()
    planned = [line for member in preview['discussion'] for line in member['planned']]
    assert planned == ['Tiếp tục thực hiện nghiên cứu']
    plans = client.get('/api/sheet-export', headers={'Authorization': 'Bearer sheet-secret'}).json()['months']['2026-09']['plans']
    assert [r[3] for r in plans] == ['Tiếp tục thực hiện nghiên cứu']                    # the Google Sheet tab


def test_admin_edited_reports_are_not_rewritten(client, no_saved_drafts):
    row = monthly(adminEditedAt='2026-09-29T00:00:00+00:00')
    with store.mutation() as conn:
        conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))
    login(client)
    listed = next(r for r in client.get('/api/reports').json()['reports'] if r['id'] == 'm1')
    assert listed['monthlyTasks']['planned'] == ['Tiếp tục thực hiện nghiên cứu', 'Nguyễn Ngọc Thừa', 'Sent from my iPhone']
