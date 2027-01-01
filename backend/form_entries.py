"""The entry.<số> of each question in a Google Form, worked out when an admin saves the form's link; never shown.

Both ways are read-only (nothing is ever sent to the form):
- a form anyone can open is read directly: its page lists the questions in order;
- a form behind a sign-in (the school's) is saved as a pre-filled link with every question filled; the ids come in
  question order and the link is kept without its answers.
"""
import json
import re
from urllib.parse import parse_qsl, urlsplit
import requests
import app_config

FORMS = {'SCHOOL_FORM_ENTRIES_JSON': ('SCHOOL_FORM_URL', app_config.SCHOOL_FIELDS),
         'ATTENDANCE_FORM_ENTRIES_JSON': ('ATTENDANCE_FORM_URL', app_config.ATTENDANCE_FIELDS)}
FORM_ID = re.compile(r'https://docs\.google\.com/forms/d/e/([\w-]+)/viewform')
DATA = re.compile(r'FB_PUBLIC_LOAD_DATA_\s*=\s*(.*?);\s*</script>', re.S)
PART = re.compile(r'_(year|month|day|hour|minute)$')


class Problem(ValueError):
    pass


def _form_id(url, what):
    match = FORM_ID.match((url or '').strip())
    if not match:
        raise Problem(f'{what} không phải link Google Forms.')
    return match.group(1)


def _mapping(ids, fields):
    if len(ids) != len(fields):
        raise Problem(f'form có {len(ids)} câu, app cần {len(fields)} câu ({", ".join(label for _, label in fields)}).')
    return json.dumps({key: ident for (key, _), ident in zip(fields, ids)}, ensure_ascii=False, sort_keys=True)


def from_link(link, fields, form):
    """The ids of a pre-filled link, in order; a date question's _year/_month/_day count once."""
    if _form_id(link, 'Link dán vào') != _form_id(form, 'Link form'):
        raise Problem('link điền sẵn là của form khác.')
    ids = []
    for name, _ in parse_qsl(urlsplit(link.strip()).query, keep_blank_values=True):
        ident = PART.sub('', name)
        if app_config.ENTRY.fullmatch(ident) and ident not in ids:
            ids.append(ident)
    if not ids:
        raise Problem('link điền sẵn chưa có câu nào được điền.')
    return _mapping(ids, fields)


def questions(form, fetch=None):
    """[(title, entry.<số>)] of a form anyone can open; Problem when it asks for a sign-in or is closed."""
    _form_id(form, 'Link form')
    try:
        page = fetch(form) if fetch else requests.get(form, timeout=15, headers={'User-Agent': 'MMLab-Reporter/1.0'}).text
    except requests.RequestException:
        raise Problem('không mở được form. Thử lại sau.')
    match = DATA.search(page)
    if not match:
        raise Problem('form cần đăng nhập nên app không tự đọc được. Hãy dán link điền sẵn của form, điền đủ mọi câu.')
    found = []
    for item in json.loads(match.group(1))[1][1] or []:
        for part in (item[4] if len(item) > 4 and item[4] else []):
            found.append(((item[1] or '').strip(), f'entry.{part[0]}'))
    return found


def has_answers(link):
    return any(app_config.ENTRY.fullmatch(PART.sub('', name)) for name, _ in parse_qsl(urlsplit(link).query))


def complete(changes, fetch=None):
    """changes with the question ids of every form whose link is saved: from a pre-filled link, or read from a new
    form. A link of the form already in use keeps the ids it has."""
    changes = dict(changes)
    for entries_key, (url_key, fields) in FORMS.items():
        raw = str(changes.get(url_key, '')).strip()
        if not raw or entries_key in changes or not FORM_ID.match(raw):
            continue
        form, current = raw.split('?', 1)[0], FORM_ID.match(app_config.value(url_key) or '')
        try:
            if has_answers(raw):
                changes[entries_key] = from_link(raw, fields, form)
            elif not current or current.group(1) != _form_id(form, ''):
                changes[entries_key] = _mapping([ident for _, ident in questions(form, fetch)], fields)
        except Problem as problem:
            raise Problem(f'{app_config.BY_KEY[url_key]["label"]}: {problem}') from None
    return changes
