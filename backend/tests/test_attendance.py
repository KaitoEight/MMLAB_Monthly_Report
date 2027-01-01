import io
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from openpyxl import Workbook

import attendance
from test_api import client, login
from test_member_accounts import ORIGIN, sign_in

HEADER = ['STT', 'Mã GV', 'Họ tên', 'Đơn vị', 'Ngày', 'Thứ', 'Số giờ', 'Check-in', 'Check-out', 'Ghi chú (giải trình)']
UNIT = 'PTN Truyền thông Đa phương tiện'
VU, NGA = ('80419', 'Nguyễn Đức Vũ'), ('80570', 'Phạm Thị Bích Nga')


def row(person, day, note=None, unit=UNIT):
    return [1, person[0], person[1], unit, day, 'Bảy', '01h10', '12:26:25', '13:36:54', note]


def workbook(*rows):
    """Same shape as the school's file: a title, the unit, a blank line, then the header on line 4."""
    book = Workbook()
    sheet = book.active
    sheet.append(['CHI TIẾT CHẤM CÔNG — Tháng 10/2026'])
    sheet.append([f'Đơn vị: {UNIT}'])
    sheet.append([])
    sheet.append(HEADER)
    for values in rows:
        sheet.append(values)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_notes_are_gathered_member_by_member():
    result = attendance.read(workbook(
        row(NGA, '05/10/2026', 'khám sức khỏe'), row(NGA, '31/10/2026'), row(NGA, '01/10/2026', 'nghỉ phép'), row(NGA, '02/10/2026', 'nghỉ phép'),
        row(VU, '31/10/2026', 'đi dạy'), row(VU, '10/10/2026', 'quên checkout'), row(VU, '03/10/2026', 'đi dạy')))
    assert result['content'].splitlines() == [
        'Nguyễn Đức Vũ (80419): ngày 03/10, 31/10: đi dạy; ngày 10/10: quên checkout.',
        'Phạm Thị Bích Nga (80570): ngày 01/10, 02/10: nghỉ phép; ngày 05/10: khám sức khỏe.']
    assert (result['month'], result['members'], result['explained'], result['warnings']) == ('10/2026', 2, 6, [])


def test_a_member_without_a_note_is_left_out_and_an_empty_file_offers_no_form():
    only_vu = attendance.read(workbook(row(VU, '31/10/2026', 'đi dạy'), row(NGA, '30/10/2026')))
    assert 'Phạm Thị Bích Nga' not in only_vu['content']
    empty = attendance.read(workbook(row(VU, '31/10/2026'), row(NGA, '30/10/2026')))
    assert (empty['month'], empty['content'], empty['form'], empty['members']) == ('10/2026', '', None, 0)


def test_the_six_reasons_are_read_however_they_are_typed():
    typed = ['Quên Check-in', 'quen check out', 'ĐI DẠY', ' nghỉ  phép. ', 'Khám sức khoẻ', 'bận việc gia đình']
    result = attendance.read(workbook(*[row(VU, f'{day:02d}/10/2026', note) for day, note in enumerate(typed, 1)]))
    assert result['warnings'] == []
    assert result['content'] == ('Nguyễn Đức Vũ (80419): ngày 01/10: quên checkin; ngày 02/10: quên checkout; ngày 03/10: đi dạy; '
                                 'ngày 04/10: nghỉ phép; ngày 05/10: khám sức khỏe; ngày 06/10: bận việc gia đình.')


def test_another_reason_is_kept_as_written_without_a_warning():
    template = 'Một trong các lí do sau:\nquên checkin\nquên checkout'
    result = attendance.read(workbook(row(VU, '31/10/2026', 'Em đi dạy buổi sáng nên chưa kịp chấm công ạ.'), row(NGA, '30/10/2026', template)))
    assert 'Nguyễn Đức Vũ (80419): ngày 31/10: Em đi dạy buổi sáng nên chưa kịp chấm công ạ.' in result['content'].splitlines()
    assert result['warnings'] == []  # the admin reads the content before opening the form


def test_a_note_of_only_punctuation_is_no_note():
    assert attendance.read(workbook(row(VU, '31/10/2026', ' . ')))['form'] is None


def test_a_note_that_cannot_be_placed_is_reported_not_dropped_silently():
    result = attendance.read(workbook(row(VU, 'hôm qua', 'đi dạy'), row(('', ''), '30/10/2026', 'nghỉ phép'), row(NGA, '29/10/2026', 'nghỉ phép')))
    assert result['content'] == 'Phạm Thị Bích Nga (80570): ngày 29/10: nghỉ phép.'
    assert result['warnings'] == ['Dòng 5, 6: có ghi chú nhưng thiếu tên hoặc ngày nên chưa đưa vào nội dung.']


def test_cells_as_excel_itself_saves_them():
    numeric = [1, 80419, 'Nguyễn Đức Vũ', UNIT, datetime(2026, 10, 31), 'Bảy', None, None, None, 'đi dạy']
    assert attendance.read(workbook(numeric))['content'] == 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.'


def test_the_same_day_twice_is_written_once():
    result = attendance.read(workbook(row(VU, '31/10/2026', 'đi dạy'), row(VU, '31/10/2026', 'đi dạy')))
    assert result['content'] == 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.'


def test_another_unit_is_flagged():
    result = attendance.read(workbook(row(VU, '31/10/2026', 'đi dạy', 'Khoa Khoa học Máy tính')))
    assert result['warnings'] == ['File có dòng của đơn vị khác: Khoa Khoa học Máy tính.']


def test_two_months_are_refused():
    with pytest.raises(ValueError, match='09/2026, 10/2026'):
        attendance.read(workbook(row(VU, '30/09/2026', 'đi dạy'), row(VU, '01/10/2026', 'đi dạy')))


@pytest.mark.parametrize('content, message', [
    (b'', 'trống'), (b'not a workbook', 'Không đọc được'), (b'\xd0\xcf\x11\xe0 old', '.xlsx'),
    (b'PK\x03\x04broken', 'Không đọc được'), (b'x' * (attendance.MAX_BYTES + 1), 'quá lớn')])
def test_a_wrong_file_gets_a_plain_answer(content, message):
    with pytest.raises(ValueError, match=message):
        attendance.read(content)


def test_a_workbook_without_the_columns_or_rows_is_refused():
    book = Workbook()
    book.active.append(['Họ tên', 'Ngày'])
    out = io.BytesIO()
    book.save(out)
    with pytest.raises(ValueError, match='tiêu đề'):
        attendance.read(out.getvalue())
    with pytest.raises(ValueError, match='ngày'):
        attendance.read(workbook())


def test_the_link_carries_the_month_and_the_exact_dropdown_option():
    form = attendance.read(workbook(row(VU, '31/10/2026', 'đi dạy')))['form']
    parts = urlsplit(form['url'])
    query = parse_qs(parts.query)
    assert parts.netloc == 'docs.google.com' and parts.path.endswith('/viewform') and query['usp'] == ['pp_url']
    assert query[attendance.FORM_ENTRIES['month']] == ['10-2026']
    assert query[attendance.FORM_ENTRIES['unit']] == ['Phòng Thí nghiệm truyền thông Đa phương tiện']
    assert form['contentEntry'] == attendance.FORM_ENTRIES['content'] and form['maxLength'] == 7000
    assert (form['month'], form['unit']) == ('10-2026', 'Phòng Thí nghiệm truyền thông Đa phương tiện')  # shown on the page


def test_a_copy_of_the_form_can_be_configured(monkeypatch):
    copy = 'https://docs.google.com/forms/d/e/1FAIpQLSfCOPY/viewform'
    monkeypatch.setenv('ATTENDANCE_FORM_URL', copy)
    monkeypatch.setenv('ATTENDANCE_FORM_ENTRIES_JSON', '{"month":"entry.1","unit":"entry.2","content":"entry.3"}')
    monkeypatch.setenv('ATTENDANCE_FORM_UNIT', 'Đơn vị thử')
    form = attendance.form_link('10-2026')
    assert form['url'].startswith(copy + '?usp=pp_url&entry.1=10-2026&entry.2=') and form['contentEntry'] == 'entry.3'
    monkeypatch.setenv('ATTENDANCE_FORM_ENTRIES_JSON', '{"month":"entry.1"}')
    with pytest.raises(ValueError, match='đủ month'):
        attendance.form_link('10-2026')
    monkeypatch.setenv('ATTENDANCE_FORM_URL', 'https://evil.test/forms')
    with pytest.raises(ValueError):
        attendance.form_link('10-2026')


def test_only_staff_may_send_the_file(client, monkeypatch):
    content = workbook(row(VU, '31/10/2026', 'đi dạy'))
    assert client.post('/api/attendance', content=content, headers=ORIGIN).status_code == 401
    assert client.post('/api/attendance', content=content).status_code == 403  # no Origin header
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.post('/api/attendance', content=content, headers=ORIGIN).status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    login(client)
    response = client.post('/api/attendance', content=content, headers={**ORIGIN, 'Content-Type': 'application/octet-stream'})
    assert response.status_code == 200, response.text
    assert response.json()['content'] == 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.'
    assert client.post('/api/attendance', content=b'nope', headers=ORIGIN).status_code == 422



def clear_months():
    import store
    with store.mutation() as conn:
        conn.execute(attendance.forms.delete())


def test_the_read_says_which_month_the_file_is_for():
    assert attendance.read(workbook(row(VU, '31/10/2026', 'đi dạy')))['period'] == '2026-10'


def test_a_month_is_kept_ready_and_an_edit_keeps_the_file_name(client):
    clear_months()
    login(client)
    assert client.get('/api/attendance').json() == {'months': []}
    first = client.put('/api/attendance/2026-10', json={'content': ' Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.\n', 'fileName': 'cham_cong_10_2026.xlsx'}, headers=ORIGIN)
    assert first.status_code == 200, first.text
    month = first.json()
    assert (month['period'], month['content'], month['fileName'], month['savedBy'], month['openedAt']) == (
        '2026-10', 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.', 'cham_cong_10_2026.xlsx', 'admin', None)
    assert month['savedAt'].endswith('+07:00') and month['form']['month'] == '10-2026'
    assert month['form']['unit'] == 'Phòng Thí nghiệm truyền thông Đa phương tiện'
    client.put('/api/attendance/2026-11', json={'content': 'Phạm Thị Bích Nga (80570): ngày 02/11: nghỉ phép.', 'fileName': 'cham_cong_11_2026.xlsx'}, headers=ORIGIN)
    edited = client.put('/api/attendance/2026-10', json={'content': 'Đã sửa.'}, headers=ORIGIN).json()
    assert (edited['content'], edited['fileName']) == ('Đã sửa.', 'cham_cong_10_2026.xlsx')
    months = client.get('/api/attendance').json()['months']
    assert [(m['period'], m['content']) for m in months] == [('2026-11', 'Phạm Thị Bích Nga (80570): ngày 02/11: nghỉ phép.'), ('2026-10', 'Đã sửa.')]


def test_opening_the_form_carries_the_content_on_screen_and_keeps_it(client):
    import school_form_link
    from sqlalchemy import func, select
    def monthly_openings():
        with school_form_link.store.engine.connect() as conn:
            return conn.execute(select(func.count()).select_from(school_form_link.history)).scalar()
    before = monthly_openings()
    clear_months()
    login(client)
    client.put('/api/attendance/2026-10', json={'content': 'Bản cũ.', 'fileName': 'cham_cong_10_2026.xlsx'}, headers=ORIGIN)
    opened = client.post('/api/attendance/2026-10/open', json={'content': '  Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.\n'}, headers=ORIGIN)
    assert opened.status_code == 200, opened.text
    info = opened.json()
    query = parse_qs(urlsplit(info['prefillUrl']).query)
    assert query[attendance.FORM_ENTRIES['content']] == ['Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.']  # edited text, trimmed
    assert query[attendance.FORM_ENTRIES['month']] == ['10-2026'] and info['omitted'] == []
    assert query[attendance.FORM_ENTRIES['unit']] == ['Phòng Thí nghiệm truyền thông Đa phương tiện']   # the unit comes from the server
    kept = client.get('/api/attendance').json()['months'][0]
    assert info['saved'] == kept and kept['content'] == 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.'
    assert kept['openedBy'] == 'admin' and kept['openedAt'].endswith('+07:00') and kept['fileName'] == 'cham_cong_10_2026.xlsx'
    assert monthly_openings() == before   # the monthly form's record is untouched, so the last-day reminder still goes out


def test_a_month_opened_before_any_save_is_kept_too(client):
    clear_months()
    login(client)
    client.post('/api/attendance/2026-09/open', json={'content': 'Phạm Thị Bích Nga (80570): ngày 01/09: nghỉ phép.'}, headers=ORIGIN)
    kept = client.get('/api/attendance').json()['months']
    assert [(m['period'], m['fileName'], bool(m['openedAt'])) for m in kept] == [('2026-09', '', True)]


def test_a_content_too_long_for_a_link_is_left_out_but_kept(client):
    clear_months()
    login(client)
    long = 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.\n' * 300
    info = client.post('/api/attendance/2026-10/open', json={'content': long}, headers=ORIGIN).json()
    assert info['omitted'] == ['Nội dung'] and attendance.FORM_ENTRIES['content'] not in info['prefillUrl']
    assert attendance.FORM_ENTRIES['month'] in info['prefillUrl'] and len(info['prefillUrl']) < 7000
    assert client.get('/api/attendance').json()['months'][0]['content'] == long.strip()


@pytest.mark.parametrize('method, path, body', [
    ('put', '/api/attendance/10-2026', {'content': 'x'}), ('put', '/api/attendance/2026-13', {'content': 'x'}),
    ('put', '/api/attendance/2026-10', {'content': '  '}), ('put', '/api/attendance/2026-10', {}),
    ('put', '/api/attendance/2026-10', {'content': 'x', 'unit': 'Khác'}), ('put', '/api/attendance/2026-10', {'content': 'x' * 50001}),
    ('put', '/api/attendance/2026-10', {'content': 'x', 'fileName': 'a' * 256}),
    ('post', '/api/attendance/2026-10/open', {'content': ' '}), ('post', '/api/attendance/1999-1/open', {'content': 'x'}),
    ('post', '/api/attendance/2026-10/open', {'content': 'x', 'fileName': 'a.xlsx'})])
def test_a_bad_request_keeps_nothing(client, method, path, body):
    clear_months()
    login(client)
    assert getattr(client, method)(path, json=body, headers=ORIGIN).status_code == 422
    assert client.get('/api/attendance').json()['months'] == []


def test_only_staff_see_save_and_open(client, monkeypatch):
    clear_months()
    body = {'content': 'Nguyễn Đức Vũ (80419): ngày 31/10: đi dạy.'}
    client.post('/api/logout', headers=ORIGIN)
    assert client.get('/api/attendance').status_code == 401
    assert client.put('/api/attendance/2026-10', json=body, headers=ORIGIN).status_code == 401
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/attendance').status_code == 403
    assert client.put('/api/attendance/2026-10', json=body, headers=ORIGIN).status_code == 403
    assert client.post('/api/attendance/2026-10/open', json=body, headers=ORIGIN).status_code == 403
    client.post('/api/logout', headers=ORIGIN)
    assert sign_in(client, 'tiepnv', 'member-pass').status_code == 200                                  # thầy Tiệp, an admin
    assert client.post('/api/attendance/2026-10/open', json=body, headers=ORIGIN).status_code == 200
    assert [m['openedBy'] for m in client.get('/api/attendance').json()['months']] == ['tiepnv']


def test_a_failed_save_never_blocks_the_form(client, monkeypatch):
    clear_months()
    login(client)
    def broken(*args, **kwargs):
        raise RuntimeError('database is down')
    monkeypatch.setattr(attendance, 'save', broken)
    r = client.post('/api/attendance/2026-10/open', json={'content': 'x'}, headers=ORIGIN)
    assert r.status_code == 200 and r.json()['prefillUrl'] and 'saved' not in r.json()
