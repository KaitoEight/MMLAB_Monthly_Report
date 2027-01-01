"""Rows for the lab's Google Sheet. An Apps Script inside the sheet pulls them with a bearer token,
so this app never holds Google credentials and the sheet owner stays in control of what is written."""
import hashlib
import hmac
import json
import os
import re
import urllib.error
import urllib.request
from datetime import date
from fastapi import HTTPException
import member_policy
import monthly_service
import app_config
import store
from discussion_report import by_member
from mmlab_pipeline.members import DIRECTORY, fold, sender_matches
from mmlab_pipeline.tasks import repair_tasks
from school_report import category
from monthly_assembly import AWARD
from settings import secret

KPI_TYPES = ('Paper', 'Đề tài', 'NCS')
KINDS = {'paper': 'Paper', 'project': 'Đề tài', 'ncs': 'NCS'}
def email_of(member_id):
    return next((m['email'] for m in DIRECTORY if m['id'] == member_id), '')
# Tab layouts in the sheet: results live in H:R of "MMYYYY", plans in H:N of "MMYYYY-will", everything in A:J of "ALL".
RESULT_COLUMNS = ('Date', 'Person in Charge', 'Type of Report', 'Title of Work', 'Status', 'Role', 'All authors', 'Venue', 'Index', 'Ranking')
ALL_COLUMNS = ('Date', 'Person in Charge', 'Type of Report', 'Title of Work', 'Status', 'Role', 'All authors', 'Venue', 'Ranking')
PLAN_COLUMNS = ('Date', 'Person in Charge', 'Type of Report', 'Title of Work', 'Index', 'Ranking')
PERIOD = re.compile(r'\d{4}-(0[1-9]|1[0-2])')


def token():
    return secret('SHEET_SYNC_TOKEN')


def authorize(header):
    """Bearer check. The endpoint does not exist (404) until a token is configured."""
    expected = token()
    if not expected:
        raise HTTPException(404, 'Chưa bật đồng bộ Google Sheet.')
    value = header or ''
    if not value.startswith('Bearer ') or not hmac.compare_digest(value[7:], expected):
        raise HTTPException(401, 'Token không hợp lệ.')


def start_period():
    value = os.getenv('SHEET_SYNC_FROM', '2026-07')
    if not PERIOD.fullmatch(value):
        raise ValueError('SHEET_SYNC_FROM phải có dạng YYYY-MM.')
    return value


def periods(now=None):
    """Months from SHEET_SYNC_FROM to the current month."""
    year, month = map(int, start_period().split('-'))
    last = (now or member_policy.current_period())
    out = []
    while f'{year:04d}-{month:02d}' <= last:
        out.append(f'{year:04d}-{month:02d}')
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def work_key(r):
    """The same work reported by several members: type plus the title without spacing, case or punctuation."""
    return r['type'], re.sub(r'[\W_]+', '', fold(r['title']))


def result_rows(records):
    """One row per credited lab member of each work, as the hand-made sheet had it ("Person in Charge").

    A work is often forwarded by one member while the email credits several (memberIds). Each of them gets a row;
    the row follows their own report of the work when they sent one, otherwise the earliest report, with the role
    of a member who did not report it as Co-author. Members paused at the date are left out (kpiMemberIds).
    """
    works = {}
    for r in sorted(records, key=lambda r: (r['date'], r['id'])):
        works.setdefault(work_key(r), []).append(r)
    rows = []
    for reports in works.values():
        credited = sorted({mid for r in reports for mid in r.get('kpiMemberIds', [])}) or [None]  # None: nobody is credited yet
        for member_id in credited:
            own = next((r for r in reports if r.get('memberId') == member_id), None)
            r = own or next((r for r in reports if member_id in r.get('kpiMemberIds', [])), reports[0])
            rows.append({'type': r['type'], 'date': r['date'], 'key': (r['date'], reports[0]['id'], member_id or 0), 'cells': [
                r['date'], email_of(member_id), r['type'], r['title'], r.get('status') or '',
                (r.get('role') or '') if own or member_id is None else 'Co-author',
                r.get('authors') or '', r.get('venue') or '', r.get('index') or '', r.get('ranking') or '']})
    return sorted(rows, key=lambda row: row['key'])


ISO = re.compile(r'(\d{4})-(\d{2})-(\d{2})')
DAY_MONTH = re.compile(r'(\d{1,2})(?:\s*[-–]\s*\d{1,2})?/(\d{1,2})(?:/(\d{4}))?')


def task_date(value, year):
    """ISO date a task is dated, or None. A range ("13-14/08/2026") counts from its first day; no date means none."""
    text = (value or '').strip()
    match = ISO.fullmatch(text)
    parts = (int(match[1]), int(match[2]), int(match[3])) if match else None
    if not parts and (match := DAY_MONTH.fullmatch(text)):
        parts = (int(match[3] or year), int(match[2]), int(match[1]))
    try:
        return date(*parts).isoformat() if parts else None
    except ValueError:
        return None


def task_type(text):
    value = fold(text)
    if AWARD.search(value):
        return 'Giải thưởng'
    if re.search(r'\bseminar\b', value):
        return 'Seminar'
    return KINDS.get(category(text) or '', 'Khác')


def done_rows(records):
    """The dated "Đã làm" lines of monthly reports, one row per owner, filed under the month of the task's own date."""
    rows, seen = [], set()
    for r in sorted(records, key=lambda r: (r['date'], r['id'])):
        if r['type'] != 'Báo cáo tháng' or r.get('deletedAt') or not r.get('memberIds'):
            continue
        manual = bool(r.get('adminEditedAt'))  # an admin's own wording is kept as written
        tasks = repair_tasks((r.get('monthlyTasks') or {}).get('done'), join_wrapped=r.get('monthlyTasksVersion') != 2 and not manual,
                             join_fragments=not manual, strip_signatures=not manual)
        for task in tasks:
            when = task_date(task['date'], int(r['date'][:4]))
            if not when:
                continue
            for member_id in member_policy.eligible_ids(r['memberIds'], when[:7]):
                key = (member_id, when, task['content'].casefold().rstrip(' .;'))
                if key in seen:
                    continue
                seen.add(key)
                text = task['content']
                index = 'Scopus' if re.search(r'(?i)\bscopus\b', text) else 'ISI' if re.search(r'(?i)\bisi\b', text) else ''
                rows.append({'type': task_type(text), 'date': when, 'cells': [when, email_of(member_id), task_type(text), text, '', '', '', '', index, '']})
    return sorted(rows, key=lambda row: (row['date'], row['cells'][1], row['cells'][3]))



def plan_rows(period):
    """The Sẽ làm lines of one monthly report, one row per member (a shared line appears once per owner)."""
    rows = []
    for member in by_member(monthly_service.read_draft(period)):
        for line in member['planned']:
            kind = 'Seminar' if re.match(r'(?i)^seminar\s*:', line) else KINDS.get(category(line) or '', '')
            rows.append(['', email_of(member['id']), kind, line, '', ''])
    return rows


def unresolved(records):
    """KPI records no member could be credited for (an email forwarded without a readable title or members).

    They are listed with their status as the app has it, under the lab member who forwarded the email when
    the sender is one (and active at that date), otherwise with the person left blank, so nothing silently disappears.
    """
    rows = []
    for r in records:
        if r['type'] not in KPI_TYPES or r.get('memberIds'):
            continue
        sender = next((hit['member']['id'] for hit in sender_matches(r.get('sender') or '')), None)
        if sender is not None and not member_policy.eligible_ids([sender], r['date']):
            continue  # paused member
        ids = [sender] if sender is not None else []
        rows.append({**r, 'memberId': sender, 'memberIds': ids, 'kpiMemberIds': ids, 'kpiEligible': True})
    return rows


def dataset():
    records, _ = store.read_reports()
    records = [member_policy.report_view(r) for r in records]
    eligible = [r for r in records if r['type'] in KPI_TYPES and r.get('kpiEligible')] + unresolved(records)
    wanted = periods()
    papers, tasks = result_rows(eligible), done_rows(records)  # grouped over all months so a work is never listed twice
    months, everything = {}, []
    for period in wanted:
        month = [row for row in papers if row['date'][:7] == period] + [row for row in tasks if row['date'][:7] == period]
        months[period] = {'results': [row['cells'] for row in month], 'plans': plan_rows(period)}
        # ALL lists the KPI kinds only (Paper, Đề tài, NCS); Seminar, Giải thưởng and Khác stay in the month tab.
        everything += [row['cells'][:8] + [row['cells'][9]] for row in month if row['type'] in KPI_TYPES]
    return {'months': months, 'all': everything,
            'headers': {'results': list(RESULT_COLUMNS), 'plans': list(PLAN_COLUMNS), 'all': list(ALL_COLUMNS)}}


def export(header, known=None):
    authorize(header)
    data = dataset()
    version = hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    if known and hmac.compare_digest(known, version):
        return {'version': version, 'unchanged': True}
    return {'version': version, 'unchanged': False, **data}


WEBHOOK = re.compile(r'https://script\.google\.com/macros/s/[\w-]+/exec')


def status():
    return {'enabled': bool(token()), 'webhook': bool(os.getenv('SHEET_SYNC_WEBHOOK_URL')), 'sheetUrl': app_config.value('SHEET_URL') or None}


def trigger():
    """Ask the sheet's Apps Script (deployed as a web app) to sync now; it pulls /api/sheet-export itself."""
    url = os.getenv('SHEET_SYNC_WEBHOOK_URL', '').strip()
    if not token() or not url:
        raise HTTPException(404, 'Chưa cấu hình nút Sync (SHEET_SYNC_WEBHOOK_URL).')
    if not WEBHOOK.fullmatch(url):
        raise HTTPException(422, 'SHEET_SYNC_WEBHOOK_URL phải là link triển khai /exec của Apps Script.')
    request = urllib.request.Request(url, data=json.dumps({'token': token()}).encode(), method='POST',
                                     headers={'Content-Type': 'text/plain; charset=utf-8'})
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode('utf-8'))
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise HTTPException(502, f'Apps Script không phản hồi hợp lệ: {error}')
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise HTTPException(502, 'Apps Script báo lỗi: ' + str(result.get('error', result) if isinstance(result, dict) else result)[:300])
    return result
