import hashlib
import hmac
import json
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.sessions import SessionMiddleware
from models import Bundle
from settings import configured, interval, mailbox, secret
import store
import intake
import mailer
import admin_reports
import monthly_service
import monthly_uploads
from monthly_report import docx_bytes
from mmlab_pipeline.members import DIRECTORY


@asynccontextmanager
async def lifespan(app):
    if len(secret('SESSION_KEY')) < 32 or not secret('ADMIN_PASSWORD_HASH'):
        raise RuntimeError('Chạy setup_local.py để tạo cấu hình đăng nhập.')
    store.init_db()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=secret('SESSION_KEY'), session_cookie='mmlab_session',
                   max_age=8 * 3600, same_site='strict', path=os.getenv('SESSION_COOKIE_PATH', '/'), https_only=os.getenv('COOKIE_SECURE', 'false') == 'true')
attempts = defaultdict(deque)


@app.middleware('http')
async def guard(request: Request, call_next):
    if request.url.path.startswith('/api/') and request.method in ('POST', 'PUT', 'DELETE', 'PATCH'):
        origins = {os.getenv('APP_ORIGIN', 'http://localhost:8080').rstrip('/')}
        if request.url.path == '/api/paper-confirm':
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


MEMBER_ACCOUNTS = {member['email'].split('@', 1)[0]: member for member in DIRECTORY}
MEMBER_ADMIN_USERS = frozenset({'tiepnv'})


def principal(request):
    username = request.session.get('user')
    role = request.session.get('role')
    if role == 'admin' and username == os.getenv('ADMIN_USER', 'admin') and 'memberId' not in request.session:
        return {'username': username, 'role': 'admin', 'memberId': None}
    member = MEMBER_ACCOUNTS.get(username) if role in ('member', 'admin') else None
    if member and request.session.get('memberId') == member['id']:
        # Resolve privileges on the server, including sessions opened before an upgrade.
        member_role = 'admin' if username in MEMBER_ADMIN_USERS else 'member'
        return {'username': username, 'role': member_role, 'memberId': member['id'], 'name': member['name']}
    raise HTTPException(401, 'Cần đăng nhập.')


def authorized(request):
    if principal(request)['role'] != 'admin':
        raise HTTPException(403, 'Chỉ admin được thực hiện thao tác này.')


@app.get('/api/health')
def health():
    with store.engine.connect() as conn:
        conn.exec_driver_sql('SELECT 1')
    return {'ok': True}


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1024)


@app.post('/api/login')
def login(data: Login, request: Request):
    key = request.client.host if request.client else 'local'
    queue = attempts[key]
    while queue and time.monotonic() - queue[0] > 300:
        queue.popleft()
    if len(queue) >= 10:
        raise HTTPException(429, 'Thử đăng nhập quá nhiều lần. Đợi 5 phút.')
    queue.append(time.monotonic())
    try:
        algorithm, rounds, salt, expected = secret('ADMIN_PASSWORD_HASH').split('$')
        if algorithm != 'pbkdf2_sha256':
            raise ValueError('Unknown hash')
        actual = hashlib.pbkdf2_hmac('sha256', data.password.encode(), bytes.fromhex(salt), int(rounds)).hex()
    except (ValueError, OSError):
        raise HTTPException(503, 'Cấu hình đăng nhập chưa hợp lệ.')
    admin_ok = hmac.compare_digest(actual, expected) and hmac.compare_digest(data.username, os.getenv('ADMIN_USER', 'admin'))
    member = MEMBER_ACCOUNTS.get(data.username)
    member_password = os.getenv('MEMBER_PASSWORD', 'mmlab')
    member_ok = member is not None and hmac.compare_digest(data.password, member_password)
    if not admin_ok and not member_ok:
        raise HTTPException(401, 'Sai tên đăng nhập hoặc mật khẩu.')
    queue.clear()
    request.session.clear()
    request.session['user'] = data.username
    request.session['role'] = 'admin' if admin_ok or (member_ok and data.username in MEMBER_ADMIN_USERS) else 'member'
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


@app.get('/api/reports')
def reports(request: Request):
    user = principal(request)
    records, snapshot = store.read_reports()
    if user['role'] == 'member':
        return {'configured': True, 'reports': records, 'mailbox': mailbox(), 'intakes': []}
    s = store.state()
    return {'configured': configured(), 'lastSync': s['finished_at'], 'mailbox': mailbox(), 'reports': records,
            'ignored': snapshot['summary']['ignored'] if snapshot else 0,
            'total': snapshot['summary']['processed'] if snapshot else 0,
            'importInfo': snapshot, 'worker': s, 'pollSeconds': interval(),
            'mailMode': mailer.mode(), 'mailDiagnostics':intake.diagnostics(s), 'intakes':intake.admin_list()}


def paper_token(request):
    value = request.headers.get('authorization','')
    if not value.startswith('Bearer '):
        raise HTTPException(404, 'Link không hợp lệ.')
    return value[7:]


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
    return admin_reports.edit(report_id, data, user['username'], member_id=user['memberId'])


@app.delete('/api/reports/{report_id}')
def delete_report(report_id: str, data: admin_reports.DeleteReport, request: Request):
    authorized(request)
    return admin_reports.delete(report_id, data.revision, request.session['user'])


@app.get('/api/monthly/schedule')
def monthly_schedule(request: Request):
    principal(request)
    return monthly_service.schedule_info()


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


@app.get('/api/monthly/{period}')
def monthly_draft(period: str, request: Request, fresh: bool=False):
    principal(request)
    try:return monthly_service.read_draft(period,fresh=fresh)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


@app.put('/api/monthly/{period}')
def save_monthly(period: str, data: monthly_service.DraftEdit, request: Request):
    authorized(request)
    try:return monthly_service.save_draft(period,data)
    except ValueError:raise HTTPException(422,'Kỳ phải có dạng YYYY-MM.')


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
    authorized(request)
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


static = Path(os.getenv('STATIC_DIR', '/app/static'))
if static.is_dir():
    # StaticFiles(html=True) only serves index.html for '/', not deep SPA links.
    # Serve the five known dashboard pages; API and unknown URLs keep their own status.
    @app.get('/{section}', include_in_schema=False)
    def dashboard_page(section: str):
        if section not in {'dashboard', 'reports', 'member', 'monthly', 'documents'}:
            raise HTTPException(404)
        return FileResponse(static / 'index.html', media_type='text/html', headers={'Cache-Control': 'no-store'})

    app.mount('/', StaticFiles(directory=static, html=True), name='dashboard')
