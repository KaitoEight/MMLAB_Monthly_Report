"""The school's monthly attendance file turned into its explanation form: rows with a note are gathered member by member into
the form's one "Nội dung" answer, one line each. The form needs a Google sign-in and its Email box ticked, so nothing is
submitted from here: an admin opens it filled in and presses Gửi. The file itself is read and forgotten; the content is kept per
month, like the monthly report, so a month stays ready until the form is sent."""
import io
import json
import re
import zipfile
from datetime import date, datetime
from urllib.parse import quote

from openpyxl import load_workbook
from sqlalchemy import Column, String, Table, Text, insert, select, update

from mmlab_pipeline.members import fold
import app_config
import school_form_link
import store

MAX_BYTES = 5 * 1024 * 1024
MAX_UNPACKED = 50 * 1024 * 1024
# Read from the form itself, and changed on the settings page. The unit is a dropdown, so it must equal the option
# exactly, small "t" included.
FORM_URL = app_config.DEFAULTS['ATTENDANCE_FORM_URL']
FORM_ENTRIES = json.loads(app_config.DEFAULTS['ATTENDANCE_FORM_ENTRIES_JSON'])
FORM_FIELDS = app_config.ATTENDANCE_FIELDS
LAB = 'truyen thong da phuong tien'
REASONS = ('quên checkin', 'quên checkout', 'đi dạy', 'nghỉ phép', 'khám sức khỏe', 'bận việc gia đình')
COLUMNS = {'code': 'magv', 'name': 'hoten', 'unit': 'donvi', 'date': 'ngay', 'note': 'ghichu'}
PERIOD = re.compile(r'\d{4}-(0[1-9]|1[0-2])')
MAX_CONTENT = 50000
# One row per month. Its own table: the last-day reminder looks at school_form_history to know the monthly form was opened.
forms = Table('attendance_forms', store.meta, Column('period', String, primary_key=True), Column('content', Text, nullable=False),
              Column('file_name', String, nullable=False), Column('saved_by', String, nullable=False), Column('saved_at', String, nullable=False),
              Column('opened_by', String), Column('opened_at', String))

def squash(text):
    return re.sub(r'[^a-z0-9]', '', fold(text))


KNOWN = {squash(reason): reason for reason in REASONS}


def cell_text(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # Excel stores a code typed as a number as 80569.0
    return '' if value is None else ' '.join(str(value).split())


def read_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(cell_text(value), '%d/%m/%Y').date()
    except ValueError:
        return None


def columns_of(row):
    found = {}
    for index, value in enumerate(row):
        label = squash(cell_text(value))
        for key, start in COLUMNS.items():
            if label.startswith(start):
                found.setdefault(key, index)
    return found if {'name', 'date', 'note'} <= set(found) else None


def workbook(content):
    if not content:
        raise ValueError('File trống.')
    if len(content) > MAX_BYTES:
        raise ValueError('File quá lớn, tối đa 5 MB.')
    if content.startswith(b'\xd0\xcf\x11\xe0'):
        raise ValueError('Đây là file .xls cũ. Mở bằng Excel, lưu lại thành .xlsx rồi chọn lại.')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
                raise ValueError('File quá lớn sau giải nén.')
        return load_workbook(io.BytesIO(content), data_only=True)
    except ValueError:
        raise
    except Exception as error:  # openpyxl fails in many ways on a file that is not really a workbook
        raise ValueError('Không đọc được file. Hãy chọn file Excel .xlsx.') from error


def table(content):
    """The rows under the header of the first sheet that has one. Line numbers are the ones Excel shows."""
    for sheet in workbook(content).worksheets:
        columns, rows = None, []
        for line, row in enumerate(sheet.iter_rows(values_only=True), 1):
            if columns is None:
                columns = columns_of(row)
                continue
            cells = {key: row[index] if index < len(row) else None for key, index in columns.items()}
            if any(cell_text(value) for value in cells.values()):
                rows.append({'line': line, **cells})
        if columns:
            return rows
    raise ValueError('Không thấy dòng tiêu đề có các cột Họ tên, Ngày và Ghi chú.')


def lines(numbers):
    return ', '.join(str(number) for number in numbers)


def line_for(person):
    who = f"{person['name']} ({person['code']})" if person['code'] else person['name']
    reasons = sorted(person['reasons'].items(), key=lambda item: min(item[1]))
    parts = [f"ngày {', '.join(day.strftime('%d/%m') for day in sorted(days))}: {reason}" for reason, days in reasons]
    return f"{who}: {'; '.join(parts)}."


def form_link(month):
    """The two short answers; the page adds "Nội dung", which an admin may still edit."""
    url = school_form_link.form_url('ATTENDANCE_FORM') or FORM_URL
    entries = school_form_link.entries('ATTENDANCE_FORM', FORM_FIELDS) or FORM_ENTRIES
    if set(entries) != set(FORM_ENTRIES):
        raise ValueError('ATTENDANCE_FORM_ENTRIES_JSON phải có đủ month, unit và content.')
    answers = {'month': month, 'unit': app_config.value('ATTENDANCE_FORM_UNIT')}
    query = '&'.join(f'{entries[key]}={quote(value, safe="")}' for key, value in answers.items())
    return {'url': f'{url}?usp=pp_url&{query}', 'contentEntry': entries['content'], 'maxLength': school_form_link.MAX_URL, **answers}


def read(content):
    rows = table(content)
    months = sorted({day.strftime('%m/%Y') for day in (read_date(row['date']) for row in rows) if day})
    if not months:
        raise ValueError('Không đọc được ngày nào trong file.')
    if len(months) > 1:
        raise ValueError(f"File có ngày của nhiều tháng ({', '.join(months)}). Mỗi lần chỉ nộp một tháng.")
    warnings, people, explained, unplaced = [], {}, 0, []
    for unit in sorted({cell_text(row.get('unit')) for row in rows} - {''}):
        if LAB not in ' '.join(fold(unit).split()):
            warnings.append(f'File có dòng của đơn vị khác: {unit}.')
    for row in rows:
        note, name, day = cell_text(row['note']).rstrip('.,; '), cell_text(row['name']), read_date(row['date'])
        if not note:
            continue
        if not name or not day:
            unplaced.append(row['line'])
            continue
        code = cell_text(row.get('code'))
        person = people.setdefault(code or fold(name), {'name': name, 'code': code, 'reasons': {}})
        person['reasons'].setdefault(KNOWN.get(squash(note), note), set()).add(day)  # another reason is kept as written
        explained += 1
    if unplaced:
        warnings.append(f'Dòng {lines(unplaced)}: có ghi chú nhưng thiếu tên hoặc ngày nên chưa đưa vào nội dung.')
    ordered = sorted(people.values(), key=lambda person: (person['code'], fold(person['name'])))
    month, year = months[0].split('/')
    return {'period': f'{year}-{month}', 'month': months[0], 'members': len(people), 'explained': explained, 'warnings': warnings,
            'content': '\n'.join(line_for(person) for person in ordered),
            'form': form_link(months[0].replace('/', '-')) if people else None}



def form_month(period):
    if not isinstance(period, str) or not PERIOD.fullmatch(period):
        raise ValueError('Tháng phải có dạng YYYY-MM.')
    return f'{period[5:]}-{period[:4]}'


def checked(content):
    content = content.strip()
    if not content:
        raise ValueError('Nội dung đang trống.')
    if len(content) > MAX_CONTENT:
        raise ValueError('Nội dung quá dài.')
    return content


def shown(row):
    return {'period': row['period'], 'content': row['content'], 'fileName': row['file_name'], 'savedBy': row['saved_by'],
            'savedAt': row['saved_at'], 'openedBy': row['opened_by'], 'openedAt': row['opened_at'], 'form': form_link(form_month(row['period']))}


def saved():
    with store.engine.connect() as conn:
        rows = conn.execute(select(forms).order_by(forms.c.period.desc())).mappings().all()
    return [shown(row) for row in rows]


def now():
    return datetime.now(school_form_link.VN).isoformat(timespec='seconds')


def save(period, content, user, file_name=None, opened=False):
    """Keeps the month's content; a new file name replaces the old one, an edit keeps it."""
    form_month(period)
    values = {'content': checked(content), 'saved_by': user, 'saved_at': now()}
    if file_name is not None:
        values['file_name'] = ' '.join(file_name.split())[:255]
    if opened:
        values.update(opened_by=user, opened_at=values['saved_at'])
    with store.mutation() as conn:
        if conn.execute(select(forms.c.period).where(forms.c.period == period)).first():
            conn.execute(update(forms).where(forms.c.period == period).values(**values))
        else:
            conn.execute(insert(forms).values(**{'period': period, 'file_name': '', **values}))
        return shown(conn.execute(select(forms).where(forms.c.period == period)).mappings().one())


def open_form(period, content):
    """The link the admin is sent to, with the content on their screen, which is kept for the month. A content too long for a
    link is left out and named in omitted, so the month and unit still arrive and the admin pastes the rest."""
    form = form_link(form_month(period))
    content = checked(content)
    filled = f"{form['url']}&{form['contentEntry']}={quote(content, safe='')}"
    fits = len(filled) <= form['maxLength']
    return {'prefillUrl': filled if fits else form['url'], 'omitted': [] if fits else ['Nội dung'], 'content': content}
