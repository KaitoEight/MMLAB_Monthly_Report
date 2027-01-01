"""Many reports at once from a CSV file an admin uploads, a list of projects for instance. The file is read the same way
twice: once to show what would happen, once to add the rows. Rows that are wrong or already there are never added."""
import csv
import hashlib
import io
import re
from datetime import date, datetime
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from mmlab_pipeline.members import fold, resolve_members
from mmlab_pipeline.normalization import normalize_ranking, normalize_role
from mmlab_pipeline.validator import LABELS, report_type
from paper_identity import counted, same_work, title_key, venue_key
from report_cleanup import DEFAULT_STATUS
from settings import mailbox
import manual_submission as manual
import member_policy
import paper_extra
import store

MAX_CHARS = 2_000_000
MAX_ROWS = 2000
# Every name a column may go by: what "Xuất CSV" writes and what people write by hand.
COLUMNS = {
    'type': ('type of report', 'type', 'loai', 'loai bao cao', 'loai cong trinh'),
    'date': ('date', 'ngay', 'ngay ket qua', 'ngay co ket qua'),
    'title': ('title of work', 'title', 'ten', 'tieu de', 'ten cong trinh', 'ten de tai', 'ten bai bao', 'ten hoat dong', 'noi dung'),
    'owner': ('person in charge', 'nguoi phu trach', 'chu nhiem', 'chu nhiem de tai'),
    'authors': ('all authors', 'authors', 'tac gia', 'tat ca tac gia', 'thanh vien', 'thanh vien tham gia', 'nguoi tham gia'),
    'venue': ('venue', 'noi cong bo', 'hoi nghi tap chi', 'don vi', 'don vi quan ly', 'co quan'),
    'status': ('status', 'trang thai', 'ket qua'),
    'role': ('role', 'vai tro'),
    'index': ('index', 'chi muc'),
    'ranking': ('ranking', 'hang', 'xep hang', 'cap', 'cap de tai'),
    'doi': ('doi', 'link tham chieu'),
}
NAMES = {name: key for key, names in COLUMNS.items() for name in names}
STATUSES = {'accepted': 'Accepted', 'da duoc chap nhan': 'Accepted', 'duoc chap nhan': 'Accepted', 'da chap nhan': 'Accepted',
            'submitted': 'Submitted', 'da nop': 'Submitted', 'published': 'Published', 'da xuat ban': 'Published',
            'revision': 'Revision', 'dang chinh sua': 'Revision', 'dang chinh sua theo phan bien': 'Revision',
            'completed': 'Completed', 'da hoan thanh': 'Completed', 'hoan thanh': 'Completed'}
ROLES = {'chu nhiem': 'First author', 'thanh vien': 'Co-author'}


def key_of(text):
    return re.sub(r'[\s/_\-]+', ' ', fold(text)).strip()


def clean(value):
    """The exported file guards a leading = + - @ with an apostrophe; a file coming back loses it."""
    value = value.strip()
    return value[1:] if re.match(r"'[=+\-@]", value) else value


def read_table(text):
    if '\ufffd' in text:
        raise HTTPException(422, 'File không phải CSV UTF-8. Trong Excel chọn Lưu thành, rồi chọn CSV UTF-8.')
    text = text.lstrip('\ufeff')
    first = text.split('\n', 1)[0]
    delimiter = max(',;\t', key=first.count)
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        table = [(reader.line_num, row) for row in reader if any(cell.strip() for cell in row)]   # the line the admin sees in the file
    except csv.Error:
        raise HTTPException(422, 'File CSV bị lỗi định dạng. Kiểm tra dấu ngoặc kép trong file.')
    if not table:
        raise HTTPException(422, 'File không có dữ liệu.')
    head = table[0][1]
    headers = [NAMES.get(key_of(cell)) for cell in head]
    if 'title' not in headers:
        raise HTTPException(422, 'Không thấy cột tên công trình. Dòng đầu của file phải là tên các cột, xem file mẫu.')
    if len(table) - 1 > MAX_ROWS:
        raise HTTPException(422, f'File có quá {MAX_ROWS} dòng.')
    ignored = [cell.strip() for cell, name in zip(head, headers) if not name and key_of(cell) not in ('stt', '')]
    return [(number, {name: clean(cell) for name, cell in zip(headers, row) if name}) for number, row in table[1:]], ignored


def read_date(value):
    """dd/mm/yyyy, yyyy-mm-dd or mm/yyyy (the first of that month)."""
    text = value.strip()
    if match := re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', text):
        year, month, day = map(int, match.groups())
    elif match := re.fullmatch(r'(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})', text):
        day, month, year = map(int, match.groups())
    elif match := re.fullmatch(r'(\d{1,2})[/\-](\d{4})', text):
        day, month, year = 1, int(match[1]), int(match[2])
    else:
        raise ValueError('format')
    parsed = date(year, month, day)
    if parsed > datetime.now(member_policy.VN).date() or parsed.year < 2000:
        raise ValueError('range')
    return parsed.isoformat()


def read_row(number, raw, default_kind, records, seen):
    """One line of the file: state new, duplicate or error, with what the admin should know."""
    problems, notes = [], []
    kind = report_type(raw.get('type', '')) or default_kind
    if kind not in manual.KINDS:
        problems.append(f"Loại không hợp lệ: {raw.get('type')}." if raw.get('type') else 'Thiếu loại.')
    work = kind in manual.WORK_KINDS
    title = raw.get('title', '')
    if len(title) < (5 if work else 1):
        problems.append('Thiếu tên công trình.')
    day = ''
    try:
        day = read_date(raw.get('date', ''))
    except ValueError:
        problems.append(f"Ngày không hợp lệ: {raw['date']}." if raw.get('date') else 'Thiếu ngày.')
    status = STATUSES.get(key_of(raw.get('status', '')))
    if raw.get('status') and key_of(raw['status']) != 'chua ro' and not status:
        problems.append(f"Trạng thái không hợp lệ: {raw['status']}.")
    owners = resolve_members(raw.get('owner', ''))
    if raw.get('owner') and len(owners) != 1:
        problems.append(f"Không nhận ra thành viên lab: {raw['owner']}.")
    authors = raw.get('authors') or (owners[0]['name'] if owners else '')
    ids = [m['id'] for m in resolve_members(authors)]
    owner = owners[0]['id'] if owners else ids[0] if len(ids) == 1 else None
    if owner and owner not in ids:
        ids = sorted([*ids, owner])
    if not ids:
        problems.append('Chưa có thành viên lab trong người phụ trách hoặc tác giả.')
    venue = raw.get('venue', '')
    if work and not venue:
        problems.append('Thiếu nơi công bố hoặc đơn vị quản lý.')
    row = {'line': number, 'type': kind, 'title': title, 'date': day,
           'people': ', '.join(m['name'] for m in resolve_members(authors)) or ', '.join(m['name'] for m in owners), 'notes': notes}
    if problems:
        return {**row, 'state': 'error', 'notes': problems}
    identity = (kind, title_key(title), venue_key(venue) if kind == 'Paper' else '')
    if identity in seen:
        return {**row, 'state': 'duplicate', 'notes': [f'Trùng với dòng {seen[identity]} trong file.']}
    twin = next((r for r in records if not r.get('deletedAt') and same_work(r, kind, title, venue)), None)
    if twin:
        return {**row, 'state': 'duplicate', 'notes': ['Đã có trong hệ thống.']}
    seen[identity] = number
    similar = next((r for r in records if counted(r) and r['type'] == kind and title_key(r['title']) == identity[1]), None)
    if similar:
        notes.append(f"Đã có mục cùng tên ở {similar.get('venue') or 'nơi khác'}.")
    role = ROLES.get(key_of(raw.get('role', ''))) or normalize_role(raw.get('role', ''))
    if kind == 'Đề tài' and not role and owners:
        role = 'First author'   # the person in charge of a project is its lead
    ranking = normalize_ranking(raw.get('ranking', '')) if kind == 'Paper' else raw.get('ranking', '')
    fields, errors = manual.checked_fields(kind, {'title': title, 'authors': authors, 'venue': venue, 'role': role,
                                                  'index': raw.get('index', ''), 'ranking': ranking})
    notes += [f"Cần bổ sung sau: {LABELS.get(e['field'], e['field'])}." for e in errors]
    if kind == 'Paper' and raw.get('doi'):
        try:
            fields = {**fields, 'doi': paper_extra.clean_doi(raw['doi']), 'doiSource': 'manual'}
        except ValueError:
            if paper_extra.HTTP_LINK.fullmatch(raw['doi']):   # a "Link tham chiếu" column holding a page, not a DOI
                fields = {**fields, 'refUrl': raw['doi'], 'refSource': 'manual'}
            else:
                notes.append(f"Bỏ qua DOI không hợp lệ: {raw['doi']}.")
    if not status and work:
        notes.append(f'Không ghi trạng thái, để mặc định {DEFAULT_STATUS}.')
    return {**row, 'state': 'new', 'record': (kind, day, owner, ids, fields, status or DEFAULT_STATUS, errors, not status)}


def plan(conn, text, default_kind):
    table, ignored = read_table(text)
    records = conn.execute(select(store.reports.c.payload).where(store.reports.c.mailbox == mailbox())).scalars().all()
    seen = {}
    return [read_row(number, raw, default_kind, records, seen) for number, raw in table], ignored


def summary(rows, ignored):
    public = [{key: value for key, value in row.items() if key != 'record'} for row in rows]
    return {'rows': public, 'ignored': ignored, **{state: sum(r['state'] == state for r in rows) for state in ('new', 'duplicate', 'error')}}


def check(text, default_kind):
    with store.engine.connect() as conn:
        return summary(*plan(conn, text, default_kind))


def add(text, default_kind, admin):
    with store.mutation() as conn:
        rows, ignored = plan(conn, text, default_kind)
        stamp = store.now()
        for row in rows:
            if row['state'] != 'new':
                continue
            kind, day, owner, ids, fields, status, errors, assumed = row['record']
            ident = 'manual-' + hashlib.sha256(f'{mailbox()}:csv:{uuid4()}'.encode()).hexdigest()
            report = manual.new_record(ident, kind, day, admin, owner, ids, fields, status, errors,
                                       'Nhập từ file CSV; chưa đối chiếu email. Index/Ranking chưa xác minh bên ngoài.')
            # An admin entered it, so it stays out of what a member may delete on their own.
            report.update(adminEditedAt=stamp, adminEditedBy=admin, **({'statusAssumed': True} if assumed else {}))
            conn.execute(store.insert(store.reports).values(id=ident, mailbox=mailbox(), payload=report))
    return {**summary(rows, ignored), 'added': sum(r['state'] == 'new' for r in rows)}
