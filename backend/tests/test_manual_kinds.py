"""The manual form takes every kind of result, and each kind reaches the reports like a mail of that kind would."""
from sqlalchemy import select
from test_api import client, login
from test_monthly import scheduled, paper
from test_member_pause_manual import paused, seed, token, fields, submit
from test_member_accounts import ORIGIN
import store


def record(ident):
    with store.engine.connect() as conn:
        return conn.execute(select(store.reports.c.payload).where(store.reports.c.id == ident)).scalar_one()


def activity(kind, title, **updates):
    return fields(**{'type': kind, 'title': title, 'venue': '', 'status': 'Accepted', 'role': '', 'index': '', 'ranking': '', 'authors': 'Thìn Đặng Văn', **updates})


def test_a_project_is_checked_as_a_project(client, paused):
    result = submit(client, fields(type='Đề tài', title='Đề tài nghiên cứu xử lý ngôn ngữ', venue='UIT', status='Completed', role='First author', index='', ranking='CS1'))
    assert result.status_code == 200, result.text
    r = record(result.json()['id'])
    assert r['type'] == 'Đề tài' and r['status'] == 'Completed' and r['ranking'] == 'CS1' and r['isValid'] and not r['issues']
    bad = submit(client, fields(type='Đề tài', title='Một đề tài khác của lab', venue='UIT', status='Accepted', role='', index='', ranking='Q1'))
    assert bad.status_code == 200 and not record(bad.json()['id'])['isValid']     # noted on the report, as for a mail


def test_seminar_award_and_ncs_need_only_a_title_and_people(client, paused):
    for kind, title in (('Seminar', 'Seminar về mô hình ngôn ngữ'), ('Giải thưởng', 'Giải Nhất Olympic'), ('NCS', 'Báo cáo chuyên đề 2')):
        result = submit(client, activity(kind, title))
        assert result.status_code == 200, result.text
        r = record(result.json()['id'])
        assert (r['type'], r['title'], r['memberIds'], r['memberId']) == (kind, title, [2], 2)
        assert r['isValid'] and not r['issues'] and r['status'] == 'Accepted' and r['venue'] == '' and r['ranking'] == ''


def test_a_paper_and_a_project_still_need_their_fields(client, paused):
    assert submit(client, fields(venue='')).status_code == 422
    assert submit(client, fields(title='abc')).status_code == 422
    assert submit(client, fields(type='Đề tài', venue='', ranking='CS1')).status_code == 422
    assert submit(client, fields(type='Báo cáo tháng')).status_code == 422
    assert submit(client, activity('Seminar', 'X', authors='Vinh-Tiep Nguyen')).status_code == 422     # the link's owner must take part


def test_status_is_accepted_when_the_form_sends_none(client, paused):
    value = fields()
    value.pop('status')
    result = submit(client, value)
    assert result.status_code == 200 and record(result.json()['id'])['status'] == 'Accepted'


def test_each_kind_reaches_the_monthly_report_and_the_school_form(scheduled, paused):
    assert submit(scheduled, activity('Seminar', 'Seminar về mô hình ngôn ngữ')).status_code == 200
    assert submit(scheduled, activity('Giải thưởng', 'Hội thi Sinh viên UIT')).status_code == 200
    assert submit(scheduled, fields(type='Đề tài', title='Đề tài xử lý ngôn ngữ tiếng Việt', venue='UIT', role='First author', index='', ranking='CS1')).status_code == 200
    login(scheduled)
    monthly = scheduled.get('/api/monthly/2026-09').json()
    body = monthly['sections']['a1']
    assert 'Seminar: Seminar về mô hình ngôn ngữ (Đặng Văn Thìn)' in body
    assert 'Giải thưởng: Hội thi Sinh viên UIT (Đặng Văn Thìn)' in body
    assert 'Đề tài: Đề tài xử lý ngôn ngữ tiếng Việt (Đặng Văn Thìn)' in body
    types = {r['type'] for r in scheduled.get('/api/reports').json()['reports']}
    assert {'Seminar', 'Giải thưởng', 'Đề tài'} <= types                                 # the dashboard's filters now have something to show


def test_the_same_title_of_the_same_kind_is_not_added_twice(client, paused):
    value = activity('Seminar', 'Seminar về mô hình ngôn ngữ')
    first = submit(client, value)
    second = submit(client, {**value, 'submissionId': fields()['submissionId'], 'title': 'SEMINAR về mô hình ngôn ngữ.'})
    assert second.json()['duplicate'] and second.json()['id'] == first.json()['id']
    other = submit(client, activity('Giải thưởng', 'Seminar về mô hình ngôn ngữ'))
    assert not other.json()['duplicate']                                                 # another kind is another thing


def test_the_same_paper_title_at_another_venue_is_added_with_a_warning(client, paused):
    seed(paper(id='earlier', title='Manual paper not available as forwarded email', venue='AraGenre 2026', memberIds=[2], memberId=2))
    result = submit(client, fields())
    assert result.status_code == 200 and not result.json()['duplicate']
    assert any('AraGenre 2026' in text for text in result.json()['warnings'])
