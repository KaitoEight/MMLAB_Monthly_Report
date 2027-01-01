import hashlib
import hmac
import json
import os
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote, urlsplit
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.middleware.sessions import SessionMiddleware
from models import Bundle
from settings import configured, interval, mailbox, secret
import store
import intake
import mailer
import admin_reports
import monthly_service
import report_mailing
import monthly_uploads
import manual_submission
import member_policy
import monthly_inline
import school_form_link
import ncs_progress
import lab_members
import sheet_export
import app_config
import google_login
import duplicates
import bulk_import
import attendance
import paper_extra
from monthly_report import docx_bytes
from mmlab_pipeline.members import DIRECTORY


@asynccontextmanager
async def lifespan(app):
    if len(secret('SESSION_KEY')) < 32 or not secret('ADMIN_PASSWORD_HASH'):
        raise RuntimeError('Chạy setup_local.py để tạo cấu hình đăng nhập.')
    store.init_db()
    member_policy.pauses()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=secret('SESSION_KEY'), session_cookie='mmlab_session',
                   max_age=8 * 3600, same_site='strict', path=os.getenv('SESSION_COOKIE_PATH', '/'), https_only=os.getenv('COOKIE_SECURE', 'false') == 'true')
attempts = defaultdict(deque)


@app.middleware('http')
async def guard(request: Request, call_next):
    if request.url.path.startswith('/api/') and request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
        # Several sites may be listed, comma-separated: while moving domain, the old one keeps working.
        origins = {origin.strip().rstrip('/') for origin in os.getenv('APP_ORIGIN', 'http://localhost:8080').split(',') if origin.strip()}
        if request.url.path in ('/api/paper-confirm', '/api/manual-papers', '/api/duplicate-confirm'):
            public = urlsplit(intake.public_base())
            origins.add(f'{public.scheme}://{public.netloc}')
        if request.headers.get('origin') not in origins:
            return JSONResponse({'error': 'Nguồn yêu cầu không hợp lệ.'}, status_code=403)
    response = await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'same-origin'
    return response


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return JSONResponse({'error': exc.detail}, status_code=exc.status_code)


def member_account(username):
    """The member whose e-mail starts with this sign-in name, read from the current roster (root can add members)."""
    return next((m for m in DIRECTORY if m['email'].split('@', 1)[0] == username), None)
# Three roles. root: the shared password account (ADMIN_USER, "mmlab"); an admin plus the debug tools.
# admin: members named in ADMIN_MEMBERS (default tiepnv), who manage reports, members' e-mail and the school form.
# member: everyone else, who can read and edit only their own reports.
MEMBER_ADMIN_USERS = frozenset(name.strip() for name in os.getenv('ADMIN_MEMBERS', 'tiepnv').split(',') if name.strip())
STAFF = ('admin', 'root')


def admin_users():
    """Usernames of the admins: the list kept in the app, else ADMIN_MEMBERS."""
    stored = member_policy.stored_admins()
    return MEMBER_ADMIN_USERS if stored is None else frozenset(stored)


def principal(request):
    username = request.session.get('user')
    role = request.session.get('role')
    # Sessions opened before roots existed carry role "admin"; the server decides, not the cookie.
    if role in STAFF and username == os.getenv('ADMIN_USER', 'admin') and 'memberId' not in request.session:
        return {'username': username, 'role': 'root', 'memberId': None}
    lab_members.refresh_if_stale()
    member = member_account(username) if role in ('member', 'admin') else None
    if member and request.session.get('memberId') == member['id']:
        # Resolve privileges on the server, including sessions opened before an upgrade.
        member_role = 'admin' if username in admin_users() else 'member'
        return {'username': username, 'role': member_role, 'memberId': member['id'], 'name': member['name']}
    raise HTTPException(401, 'Cần đăng nhập.')


def authorized(request):
    if principal(request)['role'] not in STAFF:
        raise HTTPException(403, 'Chỉ admin được thực hiện thao tác này.')


def root_only(request):
    if principal(request)['role'] != 'root':
        raise HTTPException(403, 'Chỉ tài khoản root được thực hiện thao tác này.')


@app.get('/api/health')
def health():
    with store.engine.connect() as conn:
        conn.exec_driver_sql('SELECT 1')
    return {'ok': True}


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1024)


def rate_limited(request):
    queue = attempts[request.client.host if request.client else 'local']
    while queue and time.monotonic() - queue[0] > 300:
        queue.popleft()
    if len(queue) >= 10:
        raise HTTPException(429, 'Thử đăng nhập quá nhiều lần. Đợi 5 phút.')
    queue.append(time.monotonic())
    return queue


@app.get('/api/auth/config')
def auth_config():
    return {'googleClientId': google_login.client_id() or None}


class GoogleLogin(BaseModel):
    credential: str = Field(min_length=1, max_length=8192)


@app.post('/api/login/google')
def login_google(data: GoogleLogin, request: Request):
    if not google_login.enabled():
        raise HTTPException(404, 'Đăng nhập Google chưa được bật.')
    queue = rate_limited(request)
    member = google_login.verify(data.credential)
    if member is None:
        raise HTTPException(401, 'Tài khoản Google này không nằm trong danh sách thành viên MMLab.')
    queue.clear()
    request.session.clear()
    request.session['user'] = member['email'].split('@', 1)[0]
    request.session['role'] = 'member'
    request.session['memberId'] = member['id']
    return principal(request)


@app.post('/api/login')
def login(data: Login, request: Request):
    queue = rate_limited(request)
    try:
        algorithm, rounds, salt, expected = secret('ADMIN_PASSWORD_HASH').split('$')
        if algorithm != 'pbkdf2_sha256':
            raise ValueError('Unknown hash')
        actual = hashlib.pbkdf2_hmac('sha256', data.password.encode(), bytes.fromhex(salt), int(rounds)).hex()
    except (ValueError, OSError):
        raise HTTPException(503, 'Cấu hình đăng nhập chưa hợp lệ.')
    admin_ok = hmac.compare_digest(actual, expected) and hmac.compare_digest(data.username, os.getenv('ADMIN_USER', 'admin'))
    lab_members.refresh_if_stale()
    member = member_account(data.username)
    member_password = os.getenv('MEMBER_PASSWORD', 'user')
    member_ok = member is not None and not google_login.enabled() and hmac.compare_digest(data.password, member_password)
    if not admin_ok and not member_ok:
        raise HTTPException(401, 'Sai tên đăng nhập hoặc mật khẩu.')
    queue.clear()
    request.session.clear()
    request.session['user'] = data.username
    request.session['role'] = 'root' if admin_ok else 'admin' if member_ok and data.username in admin_users() else 'member'
    if member_ok and not admin_ok:
        request.session['memberId'] = member['id']
    return principal(request)


@app.get('/api/session')
def session(request: Request):
    return principal(request)


@app.post('/api/logout')
def logout(request: Request):
    request.session.clear()
    return {'ok': True}


MONTH = r'^\d{4}-(0[1-9]|1[0-2])$'


def member_row(member):
    username = member['email'].split('@', 1)[0]
    code = member_policy.stored_codes().get(str(member['id'])) or {}
    return {'id': member['id'], 'name': member['name'], 'email': member['email'], 'username': username,
            'aliases': member['aliases'], 'added': lab_members.is_added(member['id']),
            'role': 'admin' if username in admin_users() else 'member',
            'paused': not member_policy.active(member['id']), 'pause': member_policy.pauses().get(str(member['id'])),
            'code': code.get('code', ''), 'student': bool(code.get('student'))}


def member_by_id(member_id):
    member = next((m for m in DIRECTORY if m['id'] == member_id), None)
    if member is None:
        raise HTTPException(404, 'Không có thành viên này.')
    return member


@app.get('/api/members')
def list_members(request: Request):
    authorized(request)
    return {'members': [member_row(m) for m in DIRECTORY], 'you': principal(request)['memberId'],
            'currentPeriod': member_policy.current_period()}


def not_yourself(request, member_id, message):
    """Admins manage each other but not themselves, so nobody locks themselves out by mistake."""
    if principal(request)['memberId'] == member_id:
        raise HTTPException(403, message)


class NewMember(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    name: str = Field(max_length=200)
    email: str = Field(max_length=254)
    aliases: list[str] = Field(default_factory=list, max_length=20)


@app.post('/api/members')
def add_member(data: NewMember, request: Request):
    """An admin adds someone to the lab: from then on papers that name them count for their KPI."""
    authorized(request)
    try:member = lab_members.add(data.name, data.email, data.aliases, request.session['user'], reserved={os.getenv('ADMIN_USER', 'admin')})
    except ValueError as error:raise HTTPException(422, str(error))
    return member_row(member)


@app.delete('/api/members/{member_id}')
def remove_member(member_id: int, request: Request):
    authorized(request)
    not_yourself(request, member_id, 'Bạn không xóa được chính mình.')
    try:lab_members.remove(member_id, request.session['user'])
    except PermissionError as error:raise HTTPException(409, str(error))
    except LookupError as error:raise HTTPException(404, str(error))
    return {'removed': member_id}


class PauseChange(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', populate_by_name=True)
    paused: bool
    start: str | None = Field(default=None, alias='from', pattern=MONTH)
    until: str | None = Field(default=None, pattern=MONTH)


@app.put('/api/members/{member_id}/pause')
def set_member_pause(member_id: int, data: PauseChange, request: Request):
    """An admin marks a member away (no KPI credit, no mail) from a month, until a month or until further notice."""
    authorized(request)
    member = member_by_id(member_id)
    start = data.start or member_policy.current_period()
    if data.paused and data.until is not None and data.until < start:
        raise HTTPException(422, 'Tháng cuối phải từ tháng bắt đầu trở đi.')
    def change(current):
        current = dict(current)
        if data.paused:
            current[str(member_id)] = {'from': start, 'until': data.until}
        else:
            current.pop(str(member_id), None)
        return current
    member_policy.update_pauses(change)
    member_policy.log.info('%s set pause of %s: %s', request.session['user'], member['email'],
                           f'{start} to {data.until or "further notice"}' if data.paused else 'removed')
    return member_row(member)


class CodeChange(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    code: str = Field(max_length=30, pattern=r'^[A-Za-z0-9._-]*$')
    student: bool = False


@app.put('/api/members/{member_id}/code')
def set_member_code(member_id: int, data: CodeChange, request: Request):
    """The code the school's paper workbook wants beside each author: mã GV for staff, MSSV for a student."""
    authorized(request)
    member = member_by_id(member_id)
    def change(current):
        current = dict(current)
        if data.code:
            current[str(member_id)] = {'code': data.code, 'student': data.student}
        else:
            current.pop(str(member_id), None)
        return current
    member_policy.update_codes(change)
    return member_row(member)


@app.get('/api/doi')
def doi_lookup(doi: str, request: Request):
    """What the DOI's registry (Crossref, DataCite, ...) says about it, so the edit form can fill in venue, volume and date."""
    principal(request)
    try:
        clean = paper_extra.clean_doi(doi)
    except ValueError as error:
        raise HTTPException(422, str(error))
    if not clean:
        raise HTTPException(422, 'Chưa nhập DOI.')
    try:
        found = paper_extra.lookup(clean)
    except Exception:
        raise HTTPException(502, 'Không kết nối được doi.org. Thử lại sau.')
    if found is None:
        raise HTTPException(404, 'Chưa tra được DOI này. DOI mới cấp thường vài ngày sau mới tra được.')
    return found


class PaperExport(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    ids: list[str] = Field(max_length=5000)
    label: str = Field(default='', max_length=60, pattern=r'^[A-Za-z0-9 _-]*$')


@app.post('/api/papers/export')
def export_papers(data: PaperExport, request: Request):
    """The school's paper workbook for the papers shown. Members whose code is still missing are named in a header."""
    principal(request)
    wanted = set(data.ids)
    records, _ = store.read_reports()
    content, count, missing = paper_extra.export([r for r in records if r['id'] in wanted])
    if not count:
        raise HTTPException(422, 'Không có bài báo nào trong danh sách đang xem.')
    name = 'bai-bao' + (f'-{data.label.strip().replace(" ", "-")}' if data.label.strip() else '') + '.xlsx'
    return Response(content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={
        'Content-Disposition': f'attachment; filename="{name}"',
        'X-Row-Count': str(count), 'X-Missing-Codes': quote('; '.join(missing)),
    })


@app.get('/api/ncs')
def ncs(request: Request):
    """Everyone sees every NCS, their own row first; admins and root edit every row, a member only their own."""
    user = principal(request)
    staff = user['role'] in STAFF
    editable = (lambda member_id: True) if staff else (lambda member_id: member_id == user['memberId'])
    rows = [{**row, 'mine': row['memberId'] == user['memberId']} for row in ncs_progress.read(None, editable)]
    rows.sort(key=lambda row: not row['mine'])     # stable: the others keep the lab's order
    return {'steps': [{'id': step_id, 'label': label} for step_id, label in ncs_progress.STEPS], 'rows': rows}


class NcsStep(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    id: str = Field(max_length=40)
    label: str = Field(default='', max_length=200)


class NcsChange(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    revision: int = Field(ge=0)
    pipeline: list[NcsStep] | None = Field(default=None, max_length=ncs_progress.MAX_STEPS + 5)
    startedOn: str | None = Field(default=None, max_length=10)
    steps: dict[str, Literal['doing', 'done']] = Field(default_factory=dict, max_length=ncs_progress.MAX_STEPS + 5)


@app.put('/api/ncs/{member_id}')
def set_ncs(member_id: int, data: NcsChange, request: Request):
    user = principal(request)
    if user['role'] not in STAFF and user['memberId'] != member_id:
        raise HTTPException(403, 'Bạn chỉ sửa được tiến độ của chính mình.')
    try:
        return ncs_progress.save(member_id, data.revision, data.startedOn, data.steps, request.session['user'],
                                 pipeline=None if data.pipeline is None else [s.model_dump() for s in data.pipeline])
    except LookupError as error:raise HTTPException(404, str(error))
    except ncs_progress.ConflictError as error:raise HTTPException(409, str(error))
    except ValueError as error:raise HTTPException(422, str(error))


class RoleChange(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    role: Literal['admin', 'member']


@app.put('/api/members/{member_id}/role')
def set_member_role(member_id: int, data: RoleChange, request: Request):
    """Admins decide who else is an admin. The shared root account itself is never in this list."""
    authorized(request)
    not_yourself(request, member_id, 'Bạn không đổi được quyền của chính mình.')
    member = member_by_id(member_id)
    username = member['email'].split('@', 1)[0]
    def change(current):
        names = set(current)
        names.add(username) if data.role == 'admin' else names.discard(username)
        return sorted(names)
    member_policy.update_admins(change, lambda: sorted(MEMBER_ADMIN_USERS))
    member_policy.log.info('%s set role of %s: %s', request.session['user'], member['email'], data.role)
    return member_row(member)


@app.get('/api/reports')
def reports(request: Request):
    user = principal(request)
    records, snapshot = store.read_reports()
    records = [member_policy.report_view(r) for r in records]
    directory = [{'id': m['id'], 'name': m['name'], 'email': m['email'], 'aliases': m['aliases']} for m in DIRECTORY]
    if user['role'] == 'member':
        # What this member sent and no admin has checked yet, they may delete (a mail sent by mistake).
        records = [{**r, 'canDelete': admin_reports.member_may_delete(r, user['memberId'], user['username'])} for r in records]
        return {'directory': directory, 'memberPolicies': member_policy.public_policy(), 'configured': True, 'reports': records, 'mailbox': mailbox(), 'intakes': []}
    s = store.state()
    return {'directory': directory, 'memberPolicies': member_policy.public_policy(), 'configured': configured(), 'lastSync': s['finished_at'], 'mailbox': mailbox(), 'reports': records,
            'ignored': snapshot['summary']['ignored'] if snapshot else 0,
            'total': snapshot['summary']['processed'] if snapshot else 0,
            'importInfo': snapshot, 'worker': s, 'pollSeconds': interval(),
            'mailMode': mailer.mode(), 'mailDiagnostics':intake.diagnostics(s), 'intakes':intake.admin_list(),
            'duplicatesPending': duplicates.waiting_count()}


def paper_token(request):
    value = request.headers.get('authorization','')
    if not value.startswith('Bearer '):
        raise HTTPException(404, 'Link không hợp lệ.')
    return value[7:]


class ManualLinkRequest(BaseModel):
    memberId: int = Field(strict=True, ge=1, le=100000)


@app.post('/api/manual-links')
def manual_link(data: ManualLinkRequest, request: Request):
    user = principal(request)
    if user['role'] not in STAFF and user['memberId'] != data.memberId:
        raise HTTPException(403, 'Bạn chỉ có thể tạo link cho chính mình.')
    return {'link': manual_submission.member_link(data.memberId)}


@app.get('/api/manual-papers')
def manual_paper_form(request: Request):
    return manual_submission.view(paper_token(request))


@app.post('/api/manual-papers')
def manual_paper_submit(data: manual_submission.ManualInput, request: Request):
    return manual_submission.submit(paper_token(request), data)


class DuplicateChoice(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    choice: Literal['drop', 'keep', 'replace']


@app.get('/api/duplicate-confirm')
def duplicate_question(request: Request):
    return duplicates.view(paper_token(request))


@app.post('/api/duplicate-confirm')
def duplicate_answer(data: DuplicateChoice, request: Request):
    return duplicates.answer(paper_token(request), data.choice)


@app.get('/api/paper-confirm')
def get_paper_form(request: Request):
    return intake.view(paper_token(request))


@app.post('/api/intakes/{ident}/reissue')
def reissue_paper_link(ident: str, request: Request):
    authorized(request)
    return intake.reissue(ident)


class ConfirmationMailRequest(BaseModel):
    revision: int = Field(strict=True,ge=0)
    resend: bool = Field(default=False,strict=True)


@app.get('/api/reports/{report_id}/confirmation')
def confirmation_details(report_id: str, request: Request):
    authorized(request)
    return intake.confirmation_info(report_id)


@app.post('/api/reports/{report_id}/admin-confirm')
def admin_confirm(report_id: str, data: admin_reports.ConfirmReport, request: Request):
    authorized(request)
    return admin_reports.confirm(report_id,data,request.session['user'])


@app.post('/api/reports/{report_id}/request-confirmation')
def request_confirmation(report_id: str, request: Request, data: ConfirmationMailRequest | None=None):
    authorized(request)
    return intake.create_for_report(report_id,revision=data.revision if data else None,resend=data.resend if data else False)


class PaperFields(BaseModel):
    title: str = Field(max_length=10000)
    authors: str = Field(max_length=30000)
    venue: str = Field(max_length=3000)
    role: str = Field(max_length=300)
    index: str = Field(max_length=1000)
    ranking: str = Field(max_length=300)


class PaperConfirmation(BaseModel):
    fields: PaperFields
    revision: int = Field(strict=True,ge=0)
    confirmed: bool = Field(default=True,strict=True)  # Legacy clients may still send it.


@app.post('/api/paper-confirm')
def submit_paper(data: PaperConfirmation, request: Request):
    result = intake.confirm(paper_token(request),data.fields.model_dump(),data.revision)
    return JSONResponse(result,status_code=200 if result['confirmed'] else 422)


@app.put('/api/reports/{report_id}')
def edit_report(report_id: str, data: admin_reports.EditReport, request: Request):
    authorized(request)
    return admin_reports.edit(report_id, data, request.session['user'])


@app.put('/api/reports/{report_id}/mine')
def edit_my_report(report_id: str, data: admin_reports.MemberEdit, request: Request):
    user = principal(request)
    if user['role'] != 'member':
        raise HTTPException(403, 'Dùng trang quản trị để sửa báo cáo.')
    report = admin_reports.edit(report_id, data, user['username'], member_id=user['memberId'])['report']
    return {'report': {**report, 'canDelete': admin_reports.member_may_delete(report, user['memberId'], user['username'])}}


@app.delete('/api/reports/{report_id}')
def delete_report(report_id: str, data: admin_reports.DeleteReport, request: Request):
    authorized(request)
    return admin_reports.delete(report_id, data.revision, request.session['user'])


@app.get('/api/reports/duplicates')
def waiting_duplicates(request: Request):
    authorized(request)
    return {'pairs': duplicates.waiting()}


@app.post('/api/reports/{report_id}/duplicate')
def decide_duplicate(report_id: str, data: DuplicateChoice, request: Request):
    authorized(request)
    return duplicates.resolve(report_id, data.choice, request.session['user'], by_admin=True)


class CsvUpload(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    text: str = Field(max_length=bulk_import.MAX_CHARS)
    defaultType: Literal['Paper', 'Đề tài', 'NCS', 'Seminar', 'Giải thưởng'] | None = None


@app.post('/api/reports/csv/check')
def check_csv(data: CsvUpload, request: Request):
    authorized(request)
    return bulk_import.check(data.text, data.defaultType)


@app.post('/api/reports/csv/import')
def import_csv(data: CsvUpload, request: Request):
    authorized(request)
    return bulk_import.add(data.text, data.defaultType, request.session['user'])


@app.get('/api/reports/deleted')
def deleted_reports(request: Request):
    authorized(request)
    return {'reports': [member_policy.report_view(r) for r in admin_reports.deleted()]}


@app.post('/api/reports/{report_id}/restore')
def restore_report(report_id: str, data: admin_reports.DeleteReport, request: Request):
    authorized(request)
    result = admin_reports.restore(report_id, data.revision, request.session['user'])
    return {'report': member_policy.report_view(result['report'])}


@app.delete('/api/reports/{report_id}/mine')
def delete_my_report(report_id: str, data: admin_reports.DeleteReport, request: Request):
    user = principal(request)
    if user['role'] != 'member':
        raise HTTPException(403, 'Dùng trang quản trị để xóa báo cáo.')
    return admin_reports.delete(report_id, data.revision, user['username'], member_id=user['memberId'])


@app.get('/api/monthly/schedule')
def monthly_schedule(request: Request):
    principal(request)
    return monthly_service.schedule_info()


@app.get('/api/monthly/school-forms')
def school_forms_opened(request: Request):
    authorized(request)
    return {'opened': school_form_link.opened_months()}


@app.get('/api/monthly/uploads')
def monthly_files(request: Request, period: str | None = None):
    principal(request)
    try:return monthly_uploads.list_files(period)
    except ValueError:raise HTTPException(422, 'Kỳ phải có dạng YYYY-MM.')


@app.get('/api/monthly/uploads/{ident}')
def monthly_file(ident: str, request: Request):
    principal(request)
    row = monthly_uploads.read(ident)
    return Response(row['content'], media_type=row['media_type'], headers={
        'Content-Disposition': f'attachment; filename="{row["id"]}{Path(row["name"]).suffix.lower()}"',
        'X-Content-Type-Options': 'nosniff',
    })


@app.get('/api/monthly/uploads/{ident}/preview')
def monthly_file_preview(ident: str, request: Request):
    principal(request)
    row = monthly_uploads.read(ident)
    if row['media_type'].endswith('wordprocessingml.document'):
        done, planned = monthly_uploads.extract_tasks(row['content'])
    else:
        done, planned = '', ''
    return {'id': ident, 'period': row['period'], 'name': row['name'], 'mediaType': row['media_type'],
            'done': done, 'planned': planned, 'added': bool(done or planned)}


@app.post('/api/monthly/{period}/upload')
async def upload_monthly(period: str, request: Request):
    authorized(request)
    try:
        name = request.headers.get('X-File-Name', '')
        if not name or len(name) > 500:
            raise HTTPException(422, 'Thiếu tên file.')
        from urllib.parse import unquote
        name = unquote(name)
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > monthly_uploads.MAX_BYTES:
                raise HTTPException(413, 'File không quá 10 MB.')
        return monthly_uploads.save(period, name, bytes(content))
    except ValueError:raise HTTPException(422, 'Kỳ phải có dạng YYYY-MM.')


# What a member may read of a monthly draft; the rest (statistics, review notes, source comparison) is for staff.
MEMBER_DRAFT_FIELDS = ('period', 'planPeriod', 'strategyLabel', 'signatory', 'sections', 'revision', 'generatedAt')


@app.get('/api/monthly/{period}')
def monthly_draft(period: str, request: Request, fresh: bool=False):
    user = principal(request)
    if fresh:
        authorized(request)
    try:draft = monthly_service.read_draft(period,fresh=fresh)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')
    return draft if user['role'] in STAFF else {key: draft[key] for key in MEMBER_DRAFT_FIELDS if key in draft}


@app.put('/api/monthly/{period}')
def save_monthly(period: str, data: monthly_service.DraftEdit, request: Request):
    authorized(request)
    try:return monthly_service.save_draft(period,data)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


def sheet_failures(request):
    queue = attempts['sheet:' + (request.client.host if request.client else 'local')]
    while queue and time.monotonic() - queue[0] > 300:
        queue.popleft()
    if len(queue) >= 10:
        raise HTTPException(429, 'Quá nhiều token sai. Đợi 5 phút.')
    return queue


@app.get('/api/sheet-export')
def sheet_export_data(request: Request, known: str | None = None):
    queue = sheet_failures(request)
    try:
        return sheet_export.export(request.headers.get('authorization'), known)
    except HTTPException as error:
        if error.status_code == 401:
            queue.append(time.monotonic())
        raise


@app.get('/api/sheet-sync')
def sheet_sync_status(request: Request):
    authorized(request)
    return sheet_export.status()


@app.post('/api/sheet-sync')
def sheet_sync_now(request: Request):
    authorized(request)
    return sheet_export.trigger()


@app.get('/api/monthly/{period}/school-form')
def school_form(period: str, request: Request, demo: bool=False):
    authorized(request)
    try:return school_form_link.build(period,demo)
    except ValueError as error:raise HTTPException(422,str(error))


@app.post('/api/monthly/{period}/school-form/open')
def open_school_form(period: str, request: Request):
    """An admin opens the school's form: same answer as the read, and the lab keeps a record of what was put into it."""
    authorized(request)
    try:info = school_form_link.build(period)
    except ValueError as error:raise HTTPException(422,str(error))
    if info['prefillUrl']:
        try:school_form_link.record_open(period, info, request.session['user'])
        except Exception:school_form_link.log.exception('Could not record the opened school form of %s', period)   # never block the submission
    return info


@app.post('/api/attendance')
async def read_attendance(request: Request):
    """The attendance workbook is the raw request body: this image has no multipart parser, and only one file is ever sent."""
    authorized(request)
    content = await request.body()
    try:return await run_in_threadpool(attendance.read, content)
    except ValueError as error:raise HTTPException(422,str(error))


class AttendanceSave(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    content: str = Field(max_length=attendance.MAX_CONTENT)
    fileName: str | None = Field(default=None, max_length=255)


class AttendanceOpen(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    content: str = Field(max_length=attendance.MAX_CONTENT)


class ConfigSave(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    values: dict[str, str]


@app.get('/api/config')
def read_config(request: Request):
    """Links and times an admin may change without a rebuild; what is not set here still comes from .env."""
    authorized(request)
    return app_config.shown()


@app.put('/api/config')
def save_config(data: ConfigSave, request: Request):
    authorized(request)
    try:return app_config.save(data.values, request.session['user'])
    except ValueError as error:raise HTTPException(422, str(error))


@app.get('/api/attendance')
def attendance_months(request: Request):
    authorized(request)
    return {'months': attendance.saved()}


@app.put('/api/attendance/{period}')
def save_attendance(period: str, data: AttendanceSave, request: Request):
    authorized(request)
    try:return attendance.save(period, data.content, request.session['user'], data.fileName)
    except ValueError as error:raise HTTPException(422,str(error))


@app.post('/api/attendance/{period}/open')
def open_attendance_form(period: str, data: AttendanceOpen, request: Request):
    """The form opens with what is on screen, and that content is kept for the month with the time it was opened."""
    authorized(request)
    try:info = attendance.open_form(period, data.content)
    except ValueError as error:raise HTTPException(422,str(error))
    try:info['saved'] = attendance.save(period, info.pop('content'), request.session['user'], opened=True)
    except Exception:school_form_link.log.exception('Could not keep the attendance form of %s', period)   # never block the submission
    return info


@app.get('/api/monthly/{period}/school-form/history')
def school_form_history(period: str, request: Request):
    root_only(request)
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', period):
        raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')
    return {'history': school_form_link.read_history(period)}


@app.post('/api/monthly/{period}/dismiss-legacy')
def dismiss_monthly_legacy(period: str, request: Request):
    authorized(request)
    try:return monthly_service.dismiss_legacy(period)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


@app.post('/api/monthly/{period}/line')
def edit_monthly_line(period: str, data: monthly_inline.LineEdit, request: Request):
    authorized(request)
    try:return monthly_inline.edit_line(period,data)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


@app.put('/api/monthly/{period}/school-lines')
def edit_school_lines(period: str, data: monthly_inline.SchoolEdit, request: Request):
    authorized(request)
    try:return monthly_inline.save_school(period,data)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


@app.post('/api/monthly/{period}/mail-preview')
def preview_report_email(period: str, data: report_mailing.PreviewRequest, request: Request):
    authorized(request)
    try:return report_mailing.preview(period, data, request.session['user'])
    except ValueError:raise HTTPException(422, 'Tháng hoặc địa chỉ người nhận không hợp lệ.')


@app.post('/api/monthly/{period}/mail-send', status_code=202)
def send_report_email(period: str, data: report_mailing.SendRequest, request: Request):
    authorized(request)
    return report_mailing.enqueue(period, data.token, request.session['user'])


@app.get('/api/monthly/{period}/preview')
def preview_monthly(period: str, request: Request):
    principal(request)
    try:return monthly_service.preview(period)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


@app.get('/api/monthly/{period}/{variant}.docx')
def download_monthly(period: str, variant: str, request: Request):
    principal(request)
    try:
        report=monthly_service.read_draft(period)
        content=docx_bytes(report,variant)
    except ValueError:raise HTTPException(422,'Kỳ hoặc loại báo cáo không hợp lệ.')
    return Response(content,media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                    headers={'Content-Disposition':f'attachment; filename="mmlab-{period}-{variant}.docx"'})


@app.post('/api/gmail/sync', status_code=202)
def sync(request: Request):
    authorized(request)
    if not configured():
        raise HTTPException(409, 'Chưa cấu hình App Password. Chạy lại setup_local.py và khởi động lại worker.')
    store.set_state(requested=True)
    return {'queued': True}


@app.post('/api/reports/import')
async def import_reports(request: Request):
    root_only(request)
    chunks = bytearray()
    async for chunk in request.stream():
        chunks.extend(chunk)
        if len(chunks) > 15 * 1024 * 1024:
            raise HTTPException(413, 'File vượt 15 MB.')
    try:
        bundle = Bundle.model_validate_json(bytes(chunks))
        count = store.ingest(bundle)
    except ValidationError:
        raise HTTPException(400, 'File JSON sai cấu trúc, UID hoặc số liệu tổng.')
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {'imported': count, 'duplicate': False}


# Pages of the dashboard. A reload on one of these addresses must return the app, not a 404: every page of the left menu
# (frontend/src/lib/navigation.ts) and the two old names. A test keeps this list and the menu in step.
DASHBOARD_PAGES = frozenset({'dashboard', 'reports', 'member', 'monthly', 'documents', 'ncs', 'data', 'deleted', 'duplicates', 'attendance', 'config'})  # deleted, duplicates: old links to what is now data


def add_dashboard_pages(application, static_dir):
    # StaticFiles(html=True) only serves index.html for '/', not deep SPA links.
    # Serve the known dashboard pages and the files that sit at the top of the build (favicon.svg), which this one-segment
    # route would otherwise hide from the mount below; API and unknown URLs keep their own status.
    @application.get('/{section}', include_in_schema=False)
    def dashboard_page(section: str):
        if section in DASHBOARD_PAGES:
            return FileResponse(static_dir / 'index.html', media_type='text/html', headers={'Cache-Control': 'no-store'})
        top_level = static_dir / section
        if top_level.is_file() and top_level.resolve().parent == static_dir.resolve():
            return FileResponse(top_level)
        raise HTTPException(404)

    application.mount('/', StaticFiles(directory=static_dir, html=True), name='dashboard')


static = Path(os.getenv('STATIC_DIR', '/app/static'))
if static.is_dir():
    add_dashboard_pages(app, static)
