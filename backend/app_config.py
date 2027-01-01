"""Settings an admin changes from the app instead of editing .env and rebuilding the image.

Every setting falls back to its environment variable and then to the value built into the code, so an install that
never opens the page behaves exactly as it did before, and an .env still works. The worker reads the same table as
the api, so a new address or a new sending time takes effect within seconds without restarting anything.
"""
import json
import os
import re
import time
from sqlalchemy import Column, String, Table, select
import store

table = Table('app_config', store.meta, Column('key', String, primary_key=True), Column('value', String, nullable=False),
              Column('saved_by', String, nullable=False), Column('saved_at', String, nullable=False))

CACHE_SECONDS = 5           # every request asks; the process that writes forgets at once
_cache = {'at': 0.0, 'values': {}}

ENTRY = re.compile(r'entry\.\d+')
VIEWFORM = re.compile(r'https://docs\.google\.com/forms/d/e/[\w-]+/viewform')
LINK = re.compile(r'https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?::\d{1,5})?(?:/[^\s<>"]*)?')
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}")
WEEKDAYS = ('Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật')

# The questions of each Google Form, in the order they appear on it. A form's own ids change when the form is copied
# or rebuilt, so they are configured beside its address.
SCHOOL_FIELDS = (('month', 'Tháng/năm báo cáo'), ('unit', 'Đơn vị'), ('unitCode', 'Mã đơn vị'),
                 ('a1', 'Phần A. 1'), ('a2', 'Phần A. 2'), ('b1', 'Phần B. 1'), ('b2', 'Phần B. 2'),
                 ('recommendations', 'Phần 3: Các kiến nghị'))
ATTENDANCE_FIELDS = (('month', 'Tháng'), ('unit', 'Đơn vị'), ('content', 'Nội dung'))

GROUPS = (('link', 'Link'), ('time', 'Ngày giờ'), ('mail', 'Người nhận'), ('export', 'File bài báo nộp trường'))

SETTINGS = (
    {'key': 'SCHOOL_FORM_URL', 'group': 'link', 'kind': 'form', 'default': '',
     'label': 'Form báo cáo nộp trường', 'help': ''},
    {'key': 'SCHOOL_FORM_ENTRIES_JSON', 'group': 'link', 'kind': 'entries', 'fields': SCHOOL_FIELDS, 'default': '{}',
     'label': 'Mã ô trong form báo cáo', 'help': ''},
    {'key': 'SCHOOL_FORM_UNIT', 'group': 'link', 'kind': 'text', 'default': 'Phòng Thí nghiệm Truyền thông Đa phương tiện',
     'label': 'Tên đơn vị trong form báo cáo', 'help': ''},
    {'key': 'SCHOOL_FORM_UNIT_CODE', 'group': 'link', 'kind': 'text', 'default': '6',
     'label': 'Mã đơn vị', 'help': ''},
    {'key': 'ATTENDANCE_FORM_URL', 'group': 'link', 'kind': 'form',
     'default': 'https://docs.google.com/forms/d/e/1FAIpQLSdKX93e1PN3sTlIy8NtdljtXJRfChNYvm3ZcpHvV4oK1c4DWQ/viewform',
     'label': 'Form giải trình chấm công', 'help': ''},
    {'key': 'ATTENDANCE_FORM_ENTRIES_JSON', 'group': 'link', 'kind': 'entries', 'fields': ATTENDANCE_FIELDS,
     'default': '{"month": "entry.1490759705", "unit": "entry.430856342", "content": "entry.1985486213"}',
     'label': 'Mã ô trong form giải trình', 'help': ''},
    {'key': 'ATTENDANCE_FORM_UNIT', 'group': 'link', 'kind': 'text', 'default': 'Phòng Thí nghiệm truyền thông Đa phương tiện',
     'label': 'Tên đơn vị trong form giải trình', 'help': ''},
    {'key': 'GUIDE_URL', 'group': 'link', 'kind': 'url', 'default': '',
     'label': 'Link hướng dẫn gửi báo cáo', 'help': ''},
    {'key': 'SHEET_URL', 'group': 'link', 'kind': 'url', 'default': '',
     'label': 'Google Sheet KPI', 'help': ''},

    {'key': 'MONTHLY_SEND_WEEKDAY', 'group': 'time', 'kind': 'weekday', 'default': '0',
     'label': 'Gửi báo cáo tổng hợp vào thứ', 'help': ''},
    {'key': 'MONTHLY_SEND_HOUR', 'group': 'time', 'kind': 'hour', 'default': '9',
     'label': 'Giờ gửi báo cáo tổng hợp', 'help': ''},
    {'key': 'REMINDER_DAYS_BEFORE', 'group': 'time', 'kind': 'count', 'min': 1, 'max': 21, 'default': '3',
     'label': 'Nhắc thành viên trước (ngày)', 'help': ''},
    {'key': 'SCHOOL_REMINDER_HOUR', 'group': 'time', 'kind': 'hour', 'default': '9',
     'label': 'Giờ nhắc nộp form trường', 'help': ''},
    {'key': 'POLL_SECONDS', 'group': 'time', 'kind': 'count', 'min': 60, 'max': 3600, 'default': '60',
     'label': 'Đọc email mỗi (giây)', 'help': ''},

    {'key': 'SCHOOL_REMINDER_TO', 'group': 'mail', 'kind': 'emails', 'default': 'tiepnv@uit.edu.vn',
     'label': 'Mail nhắc nộp form trường gửi cho', 'help': ''},
    {'key': 'SCHOOL_REMINDER_CC', 'group': 'mail', 'kind': 'emails', 'default': '23560056@gm.uit.edu.vn',
     'label': 'CC', 'help': ''},

    {'key': 'EXPORT_FIELD', 'group': 'export', 'kind': 'text',
     'default': 'Công nghệ Thông tin & Truyền thông (gồm: Công nghệ thông tin, Điện - Điện tử - Vi Mạch)',
     'label': 'Lĩnh vực', 'help': ''},
    {'key': 'EXPORT_GROUP', 'group': 'export', 'kind': 'text', 'default': 'PTNMMLAB',
     'label': 'Mã nhóm nghiên cứu', 'help': ''},
)
BY_KEY = {setting['key']: setting for setting in SETTINGS}
DEFAULTS = {setting['key']: setting['default'] for setting in SETTINGS}


def stored():
    """What admins have saved. Before the table exists (first boot) the environment decides, as it always did."""
    if time.monotonic() - _cache['at'] < CACHE_SECONDS:
        return _cache['values']
    try:
        with store.engine.connect() as conn:
            rows = conn.execute(select(table.c.key, table.c.value)).all()
        values = {key: value for key, value in rows if key in BY_KEY}
    except Exception:
        values = {}
    _cache.update(at=time.monotonic(), values=values)
    return values


def reset_cache():
    _cache.update(at=0.0, values={})


def value(key):
    """The value in force: what an admin saved, else the environment, else what the code ships with."""
    saved = stored().get(key)
    return saved if saved is not None else os.getenv(key, DEFAULTS.get(key, ''))


def number(key):
    try:
        return int(str(value(key)).strip())
    except (TypeError, ValueError):
        return int(DEFAULTS[key])


def within(key, low, high):
    """A number that a bad saved value cannot push out of range: the schedule must stay a real date."""
    return max(low, min(high, number(key)))


def send_weekday():
    return within('MONTHLY_SEND_WEEKDAY', 0, 6)


def send_hour():
    return within('MONTHLY_SEND_HOUR', 0, 23)


def reminder_days_before():
    return within('REMINDER_DAYS_BEFORE', 1, 21)


def school_reminder_hour():
    return within('SCHOOL_REMINDER_HOUR', 0, 23)


def problem(setting, raw):
    """What is wrong with this value, in one sentence, or None when it is fine."""
    kind, text = setting['kind'], str(raw).strip()
    if len(text) > 5000:
        return 'dài quá.'
    if kind in ('form', 'url') and not text:
        return None
    if kind == 'form':
        return None if VIEWFORM.fullmatch(text.split('?', 1)[0]) else 'phải là link viewform của Google Forms.'
    if kind == 'url':
        return None if LINK.fullmatch(text) else 'phải là một link https.'
    if kind == 'text':
        return None if 0 < len(text) <= 300 else 'không được để trống, tối đa 300 ký tự.'
    if kind == 'emails':
        parts = [part.strip() for part in text.split(',') if part.strip()]
        return None if parts and all(EMAIL.fullmatch(part) for part in parts) else 'phải là các địa chỉ email, ngăn bằng dấu phẩy.'
    if kind == 'entries':
        try:
            data = json.loads(text or '{}')
        except ValueError:
            return 'chưa đúng định dạng.'
        names = {key for key, _ in setting['fields']}
        if not isinstance(data, dict) or set(data) - names or not all(isinstance(v, str) and ENTRY.fullmatch(v) for v in data.values()):
            return 'mỗi ô phải là entry.<số>.'
        return None
    low, high = (0, 23) if kind == 'hour' else (0, 6) if kind == 'weekday' else (setting['min'], setting['max'])
    try:
        return None if low <= int(text) <= high else f'phải từ {low} đến {high}.'
    except ValueError:
        return f'phải là một số từ {low} đến {high}.'


def normalise(setting, raw):
    text = str(raw).strip()
    if setting['kind'] == 'entries':
        return json.dumps(json.loads(text or '{}'), ensure_ascii=False, sort_keys=True)
    if setting['kind'] == 'emails':
        return ', '.join(part.strip() for part in text.split(',') if part.strip())
    if setting['kind'] == 'form':
        return text.split('?', 1)[0]
    return text


def save(changes, user, fetch=None):
    """Keeps what an admin typed. A value equal to the default is dropped, so the environment decides again."""
    unknown = set(changes) - set(BY_KEY)
    if unknown:
        raise ValueError('Không có tham số ' + ', '.join(sorted(unknown)) + '.')
    import form_entries
    try:
        changes = form_entries.complete(changes, fetch)
    except form_entries.Problem as problem_text:
        raise ValueError(str(problem_text))
    bad = [f'{BY_KEY[key]["label"]}: {problem(BY_KEY[key], raw)}' for key, raw in changes.items() if problem(BY_KEY[key], raw)]
    if bad:
        raise ValueError(' '.join(bad))
    with store.mutation() as conn:
        for key, raw in changes.items():
            text = normalise(BY_KEY[key], raw)
            if text == DEFAULTS[key]:
                conn.execute(table.delete().where(table.c.key == key))
                continue
            stmt = store.insert(table).values(key=key, value=text, saved_by=user, saved_at=store.now())
            conn.execute(stmt.on_conflict_do_update(index_elements=['key'],
                                                    set_={'value': text, 'saved_by': user, 'saved_at': store.now()}))
    _cache['at'] = 0.0
    return shown()


def shown():
    """The page: every setting with the value in force and where it comes from."""
    saved = stored()
    groups = []
    for group, label in GROUPS:
        items = []
        for setting in SETTINGS:
            if setting['group'] != group or setting['kind'] == 'entries':   # worked out from the form's link
                continue
            item = {'key': setting['key'], 'label': setting['label'], 'help': setting['help'], 'kind': setting['kind'],
                    'value': value(setting['key']), 'default': setting['default'], 'changed': setting['key'] in saved}
            if setting['kind'] == 'entries':
                item['fields'] = [{'key': key, 'label': text} for key, text in setting['fields']]
            if setting['kind'] == 'weekday':
                item['options'] = [{'value': str(i), 'label': name} for i, name in enumerate(WEEKDAYS)]
            if setting['kind'] == 'count':
                item['min'], item['max'] = setting['min'], setting['max']
            items.append(item)
        groups.append({'id': group, 'label': label, 'settings': items})
    return {'groups': groups}
