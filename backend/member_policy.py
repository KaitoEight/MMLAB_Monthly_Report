"""Temporary participation pauses; lab identity and historical records stay intact."""
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from mmlab_pipeline.members import DIRECTORY, normalized_name, sender_matches
from mmlab_pipeline.tasks import without_signature_items

VN = timezone(timedelta(hours=7))
DEFAULT_PAUSES = {'7': {'from': '2026-09', 'until': None}}
SETTING_PAUSES, SETTING_ADMINS, SETTING_CODES = 'member_pauses', 'member_admins', 'member_codes'
CACHE_SECONDS = 3
_cache = {}
log = logging.getLogger('mmlab.members')


def _stored(key):
    """A setting changed inside the app, or None while nobody has changed it (the environment then gives the default).
    Every request asks, so the answer is kept for a few seconds; the process that writes it forgets at once."""
    import store
    from sqlalchemy import select
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    with store.engine.connect() as conn:
        raw = conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key == key)).scalar_one_or_none()
    value = None if raw is None else json.loads(raw)
    _cache[key] = (time.monotonic(), value)
    return value


def _update(key, change, default):
    """Read-change-write of one setting under the application's write lock, so two admins cannot overwrite each other."""
    import store
    from sqlalchemy import select
    with store.mutation() as conn:
        raw = conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key == key)).scalar_one_or_none()
        value = change(json.loads(raw) if raw is not None else default())
        stmt = store.insert(store.workflow_settings).values(key=key, value=json.dumps(value, ensure_ascii=False, sort_keys=True))
        conn.execute(stmt.on_conflict_do_update(index_elements=['key'], set_={'value': stmt.excluded.value}))
    _cache.pop(key, None)
    return value


def reset_cache():
    _cache.clear()


def stored_admins():
    return _stored(SETTING_ADMINS)


def update_admins(change, default):
    return _update(SETTING_ADMINS, change, default)


def stored_codes():
    """{'member id': {'code': 'mã GV or MSSV', 'student': bool}} for the school's paper workbook, as admins typed them."""
    return _stored(SETTING_CODES) or {}


def update_codes(change):
    return _update(SETTING_CODES, change, dict)


def env_pauses():
    return json.loads(os.getenv('MEMBER_PAUSES_JSON', json.dumps(DEFAULT_PAUSES)))


def update_pauses(change):
    return _update(SETTING_PAUSES, change, env_pauses)


def current_period():
    return datetime.now(VN).strftime('%Y-%m')


def pauses():
    data = _stored(SETTING_PAUSES)
    if data is None:
        data = env_pauses()
    if not isinstance(data, dict):
        raise ValueError('MEMBER_PAUSES_JSON phải là object.')
    for member_id, span in data.items():
        if member_id not in {str(m['id']) for m in DIRECTORY} or not isinstance(span, dict):
            raise ValueError('Cấu hình thành viên tạm vắng không hợp lệ.')
        start, end = span.get('from'), span.get('until')
        if not isinstance(start, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', start):
            raise ValueError('Tháng bắt đầu tạm vắng phải là YYYY-MM.')
        if end is not None and (not isinstance(end, str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', end) or end < start):
            raise ValueError('Tháng cuối tạm vắng phải từ tháng bắt đầu trở đi.')
    return data


def active(member_id, period=None):
    span = pauses().get(str(member_id))
    period = (period or current_period())[:7]
    return not span or period < span['from'] or (span.get('until') is not None and period > span['until'])


def eligible_ids(ids, period):
    return [mid for mid in ids if active(mid, period)]


def active_members(period=None):
    return [m for m in DIRECTORY if active(m['id'], period)]


def mail_allowed(recipient):
    return all(active(hit['member']['id']) for hit in sender_matches(recipient))


def public_policy():
    return [{'id': m['id'], 'paused': not active(m['id']), 'pause': pauses().get(str(m['id']))} for m in DIRECTORY]


def report_view(report):
    ids = eligible_ids(report.get('memberIds', []), report['date'])
    view = {**report, 'kpiMemberIds': ids, 'kpiEligible': bool(ids)}
    tasks = report.get('monthlyTasks')
    if tasks and not report.get('adminEditedAt'):
        # Stored signature lines of older emails stay out of the dashboard; an admin's own edits are left alone.
        view['monthlyTasks'] = {**tasks, **{key: without_signature_items(tasks.get(key)) for key in ('done', 'planned') if key in tasks}}
    return view


def filter_body(body, period):
    """Only explicit trailing member attribution denotes ownership, not mentions."""
    names = {normalized_name(alias): m for m in DIRECTORY for alias in (m['name'], m['email'], *m['aliases'])}
    lines = []
    for line in body.splitlines():
        suffix = re.search(r'\s+\(([^()]*)\)\s*$', line)
        owners = [names.get(normalized_name(part.strip())) for part in re.split(r'[,;]', suffix[1])] if suffix else []
        if owners and all(owners):
            retained = [m for m in owners if active(m['id'], period)]
            if not retained:
                continue
            if len(retained) != len(owners):
                line = line[:suffix.start()] + ' (' + ', '.join(m['name'] for m in retained) + ')'
        lines.append(line)
    return '\n'.join(lines)
