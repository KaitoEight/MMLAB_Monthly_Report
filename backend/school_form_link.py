"""Values for the school's Google Form, plus a pre-filled link once its question ids are configured.

The form needs a UIT Google sign-in, so nothing is submitted from here: the director opens the
link with their own account, checks the answers and presses Gửi.
"""
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from sqlalchemy import Column, Integer, JSON, String, Table, func, insert, select
import app_config
import monthly_service
import store
from school_form import form_sections

log = logging.getLogger('mmlab.school_form')
VN = timezone(timedelta(hours=7))
# The lab's own record of what went into the school's form each time an admin opened it. Only root reads the record itself
# (GET /api/monthly/{period}/school-form/history); admins see when each month was last opened. Google tells the app nothing
# about a submission.
history = Table('school_form_history', store.meta, Column('id', Integer, primary_key=True, autoincrement=True),
                Column('period', String, nullable=False), Column('opened_by', String, nullable=False),
                Column('opened_at', String, nullable=False), Column('content_hash', String, nullable=False),
                Column('omitted', JSON, nullable=False), Column('fields', JSON, nullable=False), Column('form_url', String, nullable=False))

FIELDS = app_config.SCHOOL_FIELDS          # the form's questions, in the order they appear on it
ENTRY = app_config.ENTRY
FORM_URL = app_config.VIEWFORM
MAX_URL = 7000  # Browsers and Google reject much longer links.
# Tháng/năm and Đơn vị are dropdowns: a pre-filled value must equal the option text exactly.


def form_url(prefix='SCHOOL_FORM'):
    """The viewform address without response-edit tokens (edit2=...)."""
    url = app_config.value(prefix + '_URL').split('?', 1)[0].strip()
    if url and not FORM_URL.fullmatch(url):
        raise ValueError(f'{prefix}_URL phải là link viewform của Google Forms.')
    return url or None


def entries(prefix='SCHOOL_FORM', fields=FIELDS):
    """<prefix>_ENTRIES_JSON: {"a1": "entry.123456", ...} read from the form itself."""
    data = json.loads(app_config.value(prefix + '_ENTRIES_JSON') or '{}')
    names = {key for key, _ in fields}
    if not isinstance(data, dict) or set(data) - names or not all(isinstance(v, str) and ENTRY.fullmatch(v) for v in data.values()):
        raise ValueError(f'{prefix}_ENTRIES_JSON phải ánh xạ tên ô sang entry.<số>.')
    return data


def bulleted(text):
    return '\n'.join('* ' + line.strip() for line in text.splitlines() if line.strip())


def build(period, demo=False):
    """demo=True targets a copy of the form (SCHOOL_FORM_DEMO_*) so a test never reaches the school."""
    prefix = 'SCHOOL_FORM_DEMO' if demo else 'SCHOOL_FORM'
    if demo and not form_url(prefix):
        raise ValueError('Chưa cấu hình form thử (SCHOOL_FORM_DEMO_URL).')
    report = monthly_service.read_draft(period)
    sections = form_sections(report)
    year, month = report['planPeriod'].split('-')
    values = {
        'month': f'{month}/{year}',
        'unit': app_config.value('SCHOOL_FORM_UNIT'),
        'unitCode': app_config.value('SCHOOL_FORM_UNIT_CODE'),
        **{key: bulleted(sections[key]) for key in ('a1', 'a2', 'b1', 'b2')},
        'recommendations': report['sections'].get('recommendations', '').strip(),
    }
    url, mapping = form_url(prefix), entries(prefix)
    link, omitted = None, []
    if url and mapping:
        keys = [key for key, _ in FIELDS if key in mapping and values[key]]
        def link_for(chosen):
            return f'{url}?usp=pp_url&' + '&'.join(f'{mapping[key]}={quote(values[key], safe="")}' for key in chosen)
        link = link_for(keys)
        # A link that is too long loses its longest answers first, so the short ones (month, unit, code) still arrive.
        for key in sorted(keys, key=lambda k: -len(quote(values[k], safe=''))):
            if len(link) <= MAX_URL:
                break
            keys.remove(key)
            omitted.append(key)
            link = link_for(keys)
        if len(link) > MAX_URL:
            link = None
    labels = dict(FIELDS)
    return {'demo': demo, 'demoAvailable': bool(form_url('SCHOOL_FORM_DEMO')), 'formUrl': url, 'prefillUrl': link,
            'tooLong': bool(url and mapping and link is None), 'omitted': [labels[key] for key in omitted],
            'fields': [{'key': key, 'label': label, 'value': values[key]} for key, label in FIELDS]}


def record_open(period, info, user):
    """Keep exactly what was put into the form: every answer, which ones had to be left out, who opened it and when."""
    digest = hashlib.sha256(json.dumps(info['fields'], ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    with store.engine.begin() as conn:
        conn.execute(insert(history).values(period=period, opened_by=user, opened_at=datetime.now(VN).isoformat(timespec='seconds'),
                                            content_hash=digest, omitted=info['omitted'], fields=info['fields'], form_url=info['formUrl']))


def read_history(period, limit=50):
    with store.engine.connect() as conn:
        rows = conn.execute(select(history).where(history.c.period == period).order_by(history.c.id.desc()).limit(limit)).mappings().all()
    return [{'id': r['id'], 'period': r['period'], 'openedBy': r['opened_by'], 'openedAt': r['opened_at'], 'contentHash': r['content_hash'][:12],
             'omitted': r['omitted'], 'fields': r['fields'], 'formUrl': r['form_url']} for r in rows]


def opened_months():
    """{"2026-10": "2026-11-08T09:05:00+07:00", ...}: the last time each month's form was opened, so a month already sent
    shows apart from one still to do."""
    with store.engine.connect() as conn:
        rows = conn.execute(select(history.c.period, func.max(history.c.opened_at)).group_by(history.c.period)).all()
    return {period: opened for period, opened in rows}
