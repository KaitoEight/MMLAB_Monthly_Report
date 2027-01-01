"""A list of results from a CSV file: checked first, added only when asked, and never over what is already there."""
from sqlalchemy import select
from datetime import datetime, timedelta

from test_api import client, login
from test_member_accounts import sign_in, ORIGIN
from test_member_pause_manual import paused, seed
from test_monthly import paper
import bulk_import
import member_policy
import store

HEAD = 'Loại,Ngày,Tên công trình,Người phụ trách,Tác giả,Nơi công bố,Trạng thái,Vai trò,Index,Hạng\n'
PROJECT = 'Đề tài,15/01/2026,Đề tài xử lý ngôn ngữ tiếng Việt,Đặng Văn Thìn,"Đặng Văn Thìn, Nguyễn Văn An",UIT,Completed,Chủ nhiệm,,CS1\n'
PAPER = 'Paper,20/02/2026,Một bài báo về thị giác máy tính,Nguyễn Thành Danh,"Nguyễn Thành Danh, Nguyễn Vinh Tiệp",SoICT 2026,,First author,Scopus,C-Unranked\n'


def check(c, text, kind=None):
    return c.post('/api/reports/csv/check', headers=ORIGIN, json={'text': text, 'defaultType': kind})


def add(c, text, kind=None):
    return c.post('/api/reports/csv/import', headers=ORIGIN, json={'text': text, 'defaultType': kind})


def stored():
    with store.engine.connect() as conn:
        return conn.execute(select(store.reports.c.payload)).scalars().all()


def test_only_admins_may_use_it(client, paused):
    assert check(client, HEAD + PROJECT).status_code == 401
    sign_in(client, 'thindv')
    assert check(client, HEAD + PROJECT).status_code == 403
    assert add(client, HEAD + PROJECT).status_code == 403
    assert not stored()


def test_checking_adds_nothing_and_importing_adds_what_the_check_showed(client, paused):
    login(client)
    shown = check(client, HEAD + PROJECT + PAPER).json()
    assert (shown['new'], shown['duplicate'], shown['error']) == (2, 0, 0) and not stored()
    assert shown['rows'][0]['line'] == 2 and shown['rows'][0]['people'] == 'Đặng Văn Thìn'
    result = add(client, HEAD + PROJECT + PAPER).json()
    assert result['added'] == 2
    rows = {r['type']: r for r in stored()}
    project, work = rows['Đề tài'], rows['Paper']
    assert (project['date'], project['memberId'], project['memberIds'], project['status'], project['role'], project['ranking']) == ('2026-01-15', 2, [2], 'Completed', 'First author', 'CS1')
    assert project['source'] == 'manual' and project['isValid'] and project['submittedBy'] == 'admin'
    assert (work['date'], work['memberId'], work['memberIds'], work['status'], work['statusAssumed']) == ('2026-02-20', 6, [1, 6], 'Accepted', True)
    assert client.get('/api/reports').status_code == 200


def test_a_second_upload_of_the_same_file_adds_nothing(client, paused):
    login(client)
    add(client, HEAD + PROJECT)
    again = add(client, HEAD + PROJECT).json()
    assert again['added'] == 0 and again['duplicate'] == 1 and len(stored()) == 1


def test_two_lines_of_one_file_with_the_same_work(client, paused):
    login(client)
    shown = check(client, HEAD + PROJECT + PROJECT).json()
    assert [r['state'] for r in shown['rows']] == ['new', 'duplicate'] and 'dòng 2' in shown['rows'][1]['notes'][0]
    assert add(client, HEAD + PROJECT + PROJECT).json()['added'] == 1


def test_a_deleted_report_can_be_imported_again(client, paused):
    seed(paper(id='old', type='Đề tài', title='Đề tài xử lý ngôn ngữ tiếng Việt', venue='UIT', memberIds=[2], deletedAt='2026-01-01T00:00:00+00:00'))
    login(client)
    assert add(client, HEAD + PROJECT).json()['added'] == 1


def test_a_paper_at_another_venue_is_added_with_a_note(client, paused):
    seed(paper(id='old', title='Một bài báo về thị giác máy tính', venue='MAPR 2026', memberIds=[6], memberId=6))
    login(client)
    row = check(client, HEAD + PAPER).json()['rows'][0]
    assert row['state'] == 'new' and any('MAPR 2026' in note for note in row['notes'])


def test_line_numbers_are_those_of_the_file(client, paused):
    login(client)
    text = HEAD + '\n\n' + PROJECT + 'Đề tài,15/01/2026,"Đề tài có\nhai dòng tên",Đặng Văn Thìn,,UIT,,,,\n' + PAPER
    assert [r['line'] for r in check(client, text).json()['rows']] == [4, 6, 7]


def test_wrong_lines_are_explained_and_skipped_while_good_ones_go_in(client, paused):
    login(client)
    bad = [',15/01/2026,Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,,,,',                    # no kind, none chosen
           'Khác,15/01/2026,Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,,,,',
           'Đề tài,,Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,,,,',
           'Đề tài,31/02/2026,Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,,,,',
           'Đề tài,15/01/2026,,Đặng Văn Thìn,,UIT,,,,',
           'Đề tài,15/01/2026,Tên hợp lệ của đề tài,Người Lạ,,UIT,,,,',
           'Đề tài,15/01/2026,Tên hợp lệ của đề tài,,Người Lạ,UIT,,,,',
           'Đề tài,15/01/2026,Tên hợp lệ của đề tài,Đặng Văn Thìn,,,,,,',
           'Đề tài,15/01/2026,Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,Đang chờ,,,']
    result = add(client, HEAD + '\n'.join(bad) + '\n' + PROJECT).json()
    assert result['added'] == 1 and result['error'] == len(bad)
    assert all(r['notes'] for r in result['rows'] if r['state'] == 'error')


def test_a_future_date_is_refused_like_the_form_does(client, paused):
    login(client)
    day = (datetime.now(member_policy.VN) + timedelta(days=2)).strftime('%d/%m/%Y')
    assert check(client, HEAD + f'Đề tài,{day},Tên hợp lệ của đề tài,Đặng Văn Thìn,,UIT,,,,\n').json()['error'] == 1


def test_a_file_with_no_kind_column_takes_the_chosen_kind(client, paused):
    login(client)
    text = 'Tên đề tài,Chủ nhiệm,Thành viên,Đơn vị,Cấp,Ngày,Ghi chú\nĐề tài học sâu cho ảnh y khoa,Nguyễn Thành Danh,Nguyễn Thành Danh,UIT,CS1,03/2026,xem sau\n'
    shown = check(client, text, 'Đề tài').json()
    assert shown['new'] == 1 and shown['ignored'] == ['Ghi chú']
    add(client, text, 'Đề tài')
    r = stored()[0]
    assert (r['type'], r['date'], r['ranking'], r['role']) == ('Đề tài', '2026-03-01', 'CS1', 'First author')
    assert check(client, text.replace('Đề tài học', 'Đề tài khác học'), None).json()['error'] == 1


def test_what_excel_and_the_export_write_is_read(client, paused):
    login(client)
    semicolons = '﻿' + (HEAD + PROJECT.replace('"Đặng Văn Thìn, Nguyễn Văn An"', 'Đặng Văn Thìn')).replace(',', ';')
    assert check(client, semicolons).json()['new'] == 1
    exported = ('STT,Date,Person in Charge,Type of Report,Title of Work,Status,Role,All authors,Venue,Index,Ranking\n'
                "1,2026-02-20,thindv@uit.edu.vn,Paper,'-Dash title of a paper,Accepted,Co-author,Thin Dang,X 2026,Scopus,C-Unranked\n")
    shown = check(client, exported).json()
    assert shown['new'] == 1 and shown['rows'][0]['title'] == '-Dash title of a paper' and not shown['ignored']


def test_a_file_in_another_encoding_is_refused_with_a_clear_message(client, paused):
    login(client)
    response = check(client, 'Lo�i,Ng�y\n')
    assert response.status_code == 422 and 'UTF-8' in response.json()['error']


def test_a_file_without_the_columns_is_refused(client, paused):
    login(client)
    assert 'file mẫu' in check(client, 'a,b\n1,2\n').json()['error']
    assert check(client, '').status_code == 422
    assert check(client, 'Tên,Ngày\n' + 'x,y\n' * (bulk_import.MAX_ROWS + 1)).status_code == 422


def test_a_member_cannot_delete_what_an_admin_imported(client, paused):
    login(client)
    add(client, HEAD + PROJECT)
    r = stored()[0]
    sign_in(client, 'thindv')
    listed = next(x for x in client.get('/api/reports').json()['reports'] if x['id'] == r['id'])
    assert listed['canDelete'] is False
    assert client.request('DELETE', '/api/reports/' + r['id'] + '/mine', headers=ORIGIN, json={'revision': 0}).status_code == 409


def test_imported_lines_reach_the_month_they_are_dated(client, paused):
    login(client)
    add(client, HEAD + PROJECT)
    assert 'Đề tài xử lý ngôn ngữ tiếng Việt (Đặng Văn Thìn)' in client.get('/api/monthly/2026-01').json()['sections']['a1']
