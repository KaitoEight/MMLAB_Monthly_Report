"""Member-scoped, expiring links for results without a forwarded email: papers, projects, NCS steps, seminars, awards."""
from datetime import date, datetime
import hashlib
from typing import Literal
from uuid import UUID
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from settings import secret, mailbox
from mmlab_pipeline.members import DIRECTORY, resolve_members, sender_matches
from mmlab_pipeline.validator import LABELS
from paper_identity import counted, same_work, title_key
from report_cleanup import DEFAULT_STATUS
import member_policy
import store

MAX_AGE = 30 * 86400
KINDS = ('Paper', 'Đề tài', 'NCS', 'Seminar', 'Giải thưởng')
WORK_KINDS = ('Paper', 'Đề tài')   # the kinds with venue, role, ranking; the others are a title and the people


def serializer():
    return URLSafeTimedSerializer(secret('SESSION_KEY'), salt='mmlab-manual-paper-v1')


def member_link(member_id):
    from intake import public_base
    member = next((m for m in DIRECTORY if m['id'] == member_id), None)
    if not member or not member_policy.active(member_id):
        raise HTTPException(403, 'Thành viên đang tạm dừng báo cáo KPI.')
    token = serializer().dumps({'member': member_id, 'mailbox': mailbox()})
    try:
        return public_base() + '/#submit=' + token
    except ValueError:
        raise HTTPException(503, 'Chưa cấu hình địa chỉ trang nhập công trình. Nhờ admin kiểm tra PUBLIC_BASE_URL.')


def token_member(token):
    if len(token) > 1024:
        raise HTTPException(404, 'Link không hợp lệ.')
    try:
        payload = serializer().loads(token, max_age=MAX_AGE)
    except SignatureExpired:
        raise HTTPException(410, 'Link đã hết hạn. Nhờ admin cấp link mới hoặc đăng nhập để lấy link.')
    except BadSignature:
        raise HTTPException(404, 'Link không hợp lệ.')
    member = next((m for m in DIRECTORY if type(payload.get('member')) is int and m['id'] == payload['member']), None) if isinstance(payload, dict) else None
    if not member or payload.get('mailbox') != mailbox():
        raise HTTPException(404, 'Link không hợp lệ.')
    if not member_policy.active(member['id']):
        raise HTTPException(403, 'Thành viên đang tạm dừng báo cáo KPI.')
    return member


def view(token):
    member = token_member(token)
    return {'member': {k: member[k] for k in ('id', 'name', 'email')},
            'today': datetime.now(member_policy.VN).date().isoformat(), 'expiresInDays': 30}


def decorate(body, recipient):
    """Never issue a member capability from an email's display name or authors."""
    hits = sender_matches(recipient)
    if len(hits) != 1 or not member_policy.mail_allowed(recipient) or '#submit=' in body:
        return body
    try:
        link = member_link(hits[0]['member']['id'])
    except HTTPException:
        return body  # An unavailable optional link must not block an existing receipt.
    return body + '\n\nKhông có email để forward? Bạn nhập bài báo, đề tài, seminar hoặc giải thưởng tại link riêng này:\n' + link + '\nLink dùng được 30 ngày, không cần đăng nhập. Vui lòng không chia sẻ.'


class ManualInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    submissionId: str = Field(min_length=36, max_length=36)
    type: Literal['Paper', 'Đề tài', 'NCS', 'Seminar', 'Giải thưởng'] = 'Paper'
    date: str
    title: str = Field(min_length=1, max_length=10000)
    authors: str = Field(min_length=1, max_length=30000)
    venue: str = Field(default='', max_length=3000)
    status: str = Field(default=DEFAULT_STATUS, pattern=r'^(Accepted|Submitted|Published|Revision|Completed)$')
    role: str = Field(default='', max_length=300)
    index: str = Field(default='', max_length=1000)
    ranking: str = Field(default='', max_length=300)

    @field_validator('submissionId')
    @classmethod
    def valid_uuid(cls, value):
        if str(UUID(value)) != value:
            raise ValueError('Mã gửi không hợp lệ.')
        return value

    @field_validator('date')
    @classmethod
    def valid_date(cls, value):
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value or parsed > datetime.now(member_policy.VN).date() or parsed.year < 2000:
            raise ValueError('Ngày kết quả phải hợp lệ và không nằm trong tương lai.')
        return value

    @model_validator(mode='after')
    def work_fields(self):
        if self.type in WORK_KINDS and (len(self.title) < 5 or not self.venue):
            raise ValueError('Bài báo và đề tài cần tên từ 5 ký tự trở lên và nơi công bố hoặc đơn vị quản lý.')
        return self


def checked_fields(kind, values):
    """What a report of this kind keeps, checked the way a mail's fields are. A problem is noted on the report, not refused."""
    from intake import FIELDS, validation
    fields = {key: values.get(key) or '' for key in FIELDS}
    if kind not in WORK_KINDS:
        return {**fields, 'venue': '', 'role': '', 'index': '', 'ranking': ''}, []
    model, errors = validation(fields, kind)
    return ({key: getattr(model, key) for key in FIELDS} if model else fields), errors


def new_record(ident, kind, day, by, owner, ids, fields, status, errors, note):
    stamp = store.now()
    return {'id': ident, 'sourceId': ident, 'source': 'manual', 'type': kind,
            'date': day, 'receivedAt': stamp, 'submittedAt': stamp, 'submittedBy': by,
            'dateBasis': 'declared-result-date', 'memberId': owner, 'memberIds': ids,
            **fields, 'status': status, 'forwarded': False, 'messageId': '',
            'approvalStatus': 'approved', 'approvalSource': 'automatic', 'approvedAt': stamp,
            'reportVersion': 0, 'isValid': not errors, 'taskGroup': 'unassigned',
            'missingFields': [LABELS.get(e['field'], e['field']) for e in errors if not fields.get(e['field'])],
            'invalidFields': [{'field': LABELS.get(e['field'], e['field']), 'reason': e['reason'], 'value': fields.get(e['field'])} for e in errors if fields.get(e['field'])],
            'issues': [f"{LABELS.get(e['field'], e['field'])}: {e['reason']}" for e in errors],
            'warnings': [note], 'monthlyTasks': None, 'reportPeriod': None}


def submit(token, data):
    member = token_member(token)
    ids = [m['id'] for m in resolve_members(data.authors)]
    if member['id'] not in ids:
        raise HTTPException(422, 'Tên của bạn phải có trong danh sách tác giả hoặc người tham gia. Hãy dùng họ tên đầy đủ hoặc alias đã đăng ký.')
    if not member_policy.active(member['id'], data.date):
        raise HTTPException(422, 'Thành viên không tham gia KPI trong tháng kết quả đã chọn.')
    fields, errors = checked_fields(data.type, data.model_dump())
    status = data.status if data.type in WORK_KINDS else DEFAULT_STATUS
    ident = 'manual-' + hashlib.sha256(f'{mailbox()}:{member["id"]}:{data.submissionId}'.encode()).hexdigest()
    with store.mutation() as conn:
        records = conn.execute(select(store.reports.c.payload).where(store.reports.c.mailbox == mailbox())).scalars().all()
        for row in records:
            if row['id'] == ident:
                if row.get('deletedAt'):
                    raise HTTPException(409, 'Lần gửi này đã bị xóa. Dùng form mới nếu cần nhập lại.')
                return {'id': row['id'], 'duplicate': True, 'warnings': row.get('issues', [])}
            if not row.get('deletedAt') and same_work(row, data.type, data.title, data.venue):
                return {'id': row['id'], 'duplicate': True, 'warnings': ['Công trình đã có trong hệ thống; không tạo thêm bản ghi. Liên hệ admin nếu cần bổ sung tác giả hoặc sửa thông tin.']}
        stamp = store.now()
        if sum(r.get('source') == 'manual' and r.get('memberId') == member['id'] and r.get('submittedAt', '')[:10] == stamp[:10] for r in records) >= 100:
            raise HTTPException(429, 'Đã đạt giới hạn 100 công trình mỗi ngày.')
        report = new_record(ident, data.type, data.date, member['email'], member['id'], ids, fields, status, errors,
                            'Kết quả do thành viên khai báo thủ công; chưa đối chiếu email. Index/Ranking chưa xác minh bên ngoài.')
        conn.execute(store.insert(store.reports).values(id=ident, mailbox=mailbox(), payload=report))
        # Same title elsewhere: perhaps a journal version, perhaps the same paper under another venue name. Say so, do not refuse.
        similar = next((r for r in records if counted(r) and r['type'] == data.type and title_key(r['title']) == title_key(data.title)), None)
    return {'id': ident, 'duplicate': False,
            'warnings': report['issues'] + ([f"Đã có mục cùng tên ở {similar.get('venue') or 'nơi khác'}. Nếu là một công trình, báo admin xóa bản thừa."] if similar else [])}
