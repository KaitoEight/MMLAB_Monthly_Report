"""Shared monthly threads and the reminder (reviewed by an admin, or sent by the scheduler on the Friday before the last
Monday); no direct SMTP. The school gets the Google Form, never a mail."""
import hashlib
import json
import os
import re
from typing import Literal
from urllib.parse import urlsplit
from itsdangerous import URLSafeTimedSerializer, BadData
from pydantic import BaseModel, ConfigDict, Field, field_validator
from fastapi import HTTPException
from sqlalchemy import select
import app_config
import store
import member_policy
from monthly_report import next_period, validate_period
from settings import mailbox, secret

GROUP_KINDS = {'monthly-group', 'group-reminder'}
EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,63}")


def addresses(values):
    if not isinstance(values, list) or len(values) > 30:
        raise ValueError('Danh sách người nhận không hợp lệ.')
    result = []
    for value in values:
        if not isinstance(value, str) or len(value) > 254 or not EMAIL.fullmatch(value):
            raise ValueError('Mỗi người nhận phải là một địa chỉ email, không kèm tên hoặc xuống dòng.')
        value = value.lower()
        if value not in result:
            result.append(value)
    return result


def recipients():
    return [m['email'] for m in member_policy.active_members()]


def subject(period):
    return f'[MMLab] Báo cáo công tác tháng {month_text(period)}'


def thread_key(period):
    return f'mail-thread:{mailbox()}:lab:{period}'


def message_id(ident):
    return f'<mmlab-{ident}-initial@{mailbox().split("@")[1]}>'


def prepare(conn, row):
    """Freeze recipients and reply headers immediately before claiming a send."""
    payload = dict(row['payload'])
    if payload.get('kind') not in GROUP_KINDS:
        return payload
    requested = addresses(payload.get('recipients', []))
    payload['recipients'] = [address for address in requested if member_policy.mail_allowed(address)]
    payload['message_id'] = message_id(row['id'])
    payload['reply_to'] = mailbox()
    payload['shared'] = True
    previous = conn.execute(select(store.workflow_settings.c.value).where(
        store.workflow_settings.c.key == payload['thread_key'])).scalar_one_or_none()
    if previous:
        previous = json.loads(previous)
        payload['in_reply_to'] = previous['last']
        payload['references'] = ' '.join(dict.fromkeys([previous['root'], previous['last']]))
        payload['subject'] = 'Re: ' + payload['subject'].removeprefix('Re: ')
    return payload


def record_sent(conn, payload):
    if payload.get('kind') not in GROUP_KINDS:
        return
    key = payload['thread_key']
    previous = conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key == key)).scalar_one_or_none()
    root = json.loads(previous)['root'] if previous else payload['message_id']
    value = json.dumps({'root': root, 'last': payload['message_id']})
    stmt = store.insert(store.workflow_settings).values(key=key, value=value)
    conn.execute(stmt.on_conflict_do_update(index_elements=['key'], set_={'value': value}))


# Who signs a mail: the reminder carries the name of the person who sends it (N.V.Tiệp for tiepnv);
# the summary the scheduler sends at the end of the month is the bot's.
SIGNATURES = {'tiepnv': 'N.V.Tiệp'}
BOT_SIGNATURE = 'MMLab Bot'


def signature(sender=None):
    """Signature of a mail sent from this account; the shared admin account and unknown senders sign as the lab."""
    return SIGNATURES.get(sender, 'MMLab')


def reports_url():
    from intake import public_base
    try:
        return public_base() + '/reports'
    except ValueError:
        return ''




def monthly_url():
    from intake import public_base
    try:
        return public_base() + '/monthly'
    except ValueError:
        return ''


# On the last day of the month the director (not the school: it gets the form only) is reminded to fill the school's form,
# with a copy to whoever helps him.
FORM_REMINDER_KIND = 'form-reminder'


def form_reminder_recipients():
    """(to, cc) from the settings page, comma separated."""
    split = lambda name: addresses([v.strip() for v in app_config.value(name).split(',') if v.strip()])
    return split('SCHOOL_REMINDER_TO'), split('SCHOOL_REMINDER_CC')


def form_reminder_body(period):
    url = monthly_url()
    return (f'Em chào thầy,\n\nHôm nay là ngày cuối tháng {int(period[5:7])}. Báo cáo tháng {month_text(period)} của MMLab đã được tổng hợp, '
            'thầy nhớ nộp báo cáo cho trường nhé.\n\n'
            + (f'Thầy vào {url}, bấm "Điền form báo cáo", xem lại rồi bấm Gửi trên form của trường.' if url
               else 'Thầy vào trang Báo cáo tháng, bấm "Điền form báo cáo", xem lại rồi bấm Gửi trên form của trường.')
            + f'\n\nEm cảm ơn thầy.\nThân ái và quyết thắng\n{BOT_SIGNATURE}')


def enqueue_school_reminder(period):
    """Once per month, and not when an admin already opened the school's form for this month."""
    from school_form_link import history
    ident = 'form-reminder-' + hashlib.sha256(f'{mailbox()}:{period}'.encode()).hexdigest()
    to, cc = form_reminder_recipients()
    if not to:
        return False
    with store.mutation() as conn:
        if conn.execute(select(store.outbox.c.id).where(store.outbox.c.id == ident)).first():
            return False
        if conn.execute(select(history.c.id).where(history.c.period == period)).first():
            return False
        payload = {'kind': FORM_REMINDER_KIND, 'period': period, 'subject': f'[MMLab] Nhắc nộp báo cáo tháng {month_text(period)} cho trường',
                   'body': form_reminder_body(period), 'recipients': to, 'cc': cc, 'created_by': 'scheduler'}
        conn.execute(store.insert(store.outbox).values(id=ident, recipient=', '.join(to), payload=payload,
            status='pending', attempts=0, next_attempt=0))
    return True


def month_text(period):
    return f'{int(period[5:7])}/{period[:4]}'


def next_month_text(period, plan_period):
    """The month number alone, with the year only when the plan falls in another year."""
    return str(int(plan_period[5:7])) if plan_period[:4] == period[:4] else month_text(plan_period)


def reminder_body(period, plan_period, sender=None):
    """Plain words, the way a colleague would write it; the months are written as people say them."""
    return (f'Chào mọi người,\n\nMọi người gửi giúp báo cáo tháng {month_text(period)} về {mailbox()} nhé. Có hai phần:\n\n'
            '1. Kết quả mới (bài báo, seminar, giải thưởng, nghiệm thu đề tài): ai chưa gửi thì forward email về địa chỉ trên.\n'
            f'2. Công việc khác: viết hai mục "Đã" (việc đã làm trong tháng {int(period[5:7])}) và "Sẽ" (kế hoạch tháng {next_month_text(period, plan_period)}). '
            'Mỗi việc một dòng, nhớ ghi họ tên.'
            + guide_hint() + forward_hint('Nếu không có email để forward thì vào')
            + f'\n\nCảm ơn mọi người.\n{signature(sender)}')


def guide_hint():
    """The guide the lab keeps on Google Docs; its address is set on the settings page."""
    url = app_config.value('GUIDE_URL').strip()
    return f'\n\nHướng dẫn chi tiết gửi báo cáo tháng tại link sau: {url}' if url else ''


def forward_hint(lead):
    url = reports_url()
    return f'\n\n{lead} {url}, chọn "Nhập công trình" rồi điền trực tiếp.' if url else ''


def digest_body(period, plan_period):
    """The mail the scheduler sends at the end of the month; written without "I", it is a bot's mail."""
    return (f'Chào mọi người,\n\nBáo cáo tháng {month_text(period)} đã được tổng hợp từ các email mọi người gửi. Mời mọi người xem hai file đính kèm:\n\n'
            f'1. Báo cáo chi tiết: việc đã làm trong tháng {int(period[5:7])} và kế hoạch tháng {next_month_text(period, plan_period)}.\n'
            '2. Báo cáo tổng hợp: số bài báo, nhiệm vụ của NCS, tình hình đề tài và các nội dung khác.'
            + forward_hint('Nếu còn bài báo chưa gửi mà không có email để forward thì vào') + f'\n\nCảm ơn mọi người.\n{BOT_SIGNATURE}')


class PreviewRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    kind: Literal['reminder']
    # Older pages still send the report's revision; the reminder takes nothing from the report, so it is not checked.
    revision: int | None = Field(default=None, ge=0)
    # None: the default list (all active members for a reminder). An explicit list is exactly who gets the mail.
    recipients: list[str] | None = Field(default=None, max_length=30)
    # The admin's own wording, typed over the preview. It is kept for the next months and for the automatic reminder;
    # None shows the kept wording (or the generated text when nothing was kept). reset forgets the kept wording.
    subject: str | None = None
    body: str | None = None
    reset: bool = False

    @field_validator('recipients')
    @classmethod
    def validate_addresses(cls, values):
        return None if values is None else addresses(values)


class SendRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    token: str = Field(min_length=10, max_length=16000)


def signer():
    return URLSafeTimedSerializer(secret('SESSION_KEY'), salt='mmlab-reviewed-mail-v2')


MAX_BODY = 6000
CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def clean(field, value):
    """The subject or body as the admin typed it, validated so a kept or sent text can never inject a header."""
    if field == 'subject':
        value = CONTROL.sub('', value).strip()
        if not value or len(value) > 200 or '\n' in value or '\r' in value:
            raise HTTPException(422, 'Tiêu đề phải nằm trên một dòng, không để trống, tối đa 200 ký tự.')
        return value
    value = CONTROL.sub('', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    if not value or len(value) > MAX_BODY:
        raise HTTPException(422, f'Nội dung email không được để trống và tối đa {MAX_BODY} ký tự.')
    return value


def text_key():
    return f'reminder_text:{mailbox()}'


def generated(period, sender=None):
    return {'subject': subject(period), 'body': reminder_body(period, next_period(period), sender)}


def move_months(text, written_for, period):
    """Wording written for one month, its month numbers moved to another: "10/2026", "tháng 10" and the plan's
    "tháng 11" become the new month's. Other numbers (a day, a link) are left as typed."""
    if written_for == period:
        return text
    current, plan = str(int(written_for[5:7])), next_month_text(written_for, next_period(written_for))
    moved = {month_text(written_for): month_text(period), current: str(int(period[5:7])),
             plan: next_month_text(period, next_period(period))}
    pattern = (rf'(?<![\d/]){re.escape(month_text(written_for))}(?![\d/])'
               rf'|(?<=[Tt]háng )(?:{re.escape(plan)}|{re.escape(current)})(?![\d/])')
    return re.sub(pattern, lambda match: moved[match[0]], text)


# A link to this app that the admin typed before the site moved. The kept wording is never regenerated (that would throw
# away what they wrote), so the address inside it is brought up to date as the mail goes out. Only links on another
# address this app answers on are touched; the guide on Google Docs and anything else stay exactly as typed.
LINK = re.compile(r'https?://[^\s<>"\'\\]+')


def move_host(text):
    from intake import public_base
    try:
        base = public_base()
    except ValueError:
        return text
    others = [o.strip().rstrip('/') for o in os.getenv('APP_ORIGIN', '').split(',') if o.strip()]
    others = [o for o in others if urlsplit(o).netloc not in ('', urlsplit(base).netloc)]
    if not others:
        return text
    path = urlsplit(base).path.rstrip('/')

    def rebase(match):
        url = match[0].rstrip('.,;:')          # punctuation after the link is not part of it
        tail = match[0][len(url):]
        for origin in others:
            if url == origin or url.startswith(origin + '/'):
                rest = url[len(origin):]
                if path and (rest == path or rest.startswith(path + '/')):
                    rest = rest[len(path):]    # the app may sit under a sub-path on both addresses
                return base + rest + tail
        return match[0]
    return LINK.sub(rebase, text)


def kept(conn):
    value = conn.execute(select(store.workflow_settings.c.value).where(
        store.workflow_settings.c.key == text_key())).scalar_one_or_none()
    return json.loads(value) if value else {}


def wording(conn, period, sender=None):
    """The subject and body for this month: the admin's kept wording, moved to this month, or the generated text."""
    saved, default = kept(conn), generated(period, sender)
    return {field: move_host(move_months(saved[field]['text'], saved[field]['period'], period)) if field in saved else default[field]
            for field in ('subject', 'body')}


def keep(conn, period, request, admin):
    """Remember what the admin typed, so the dialog opens with it next time and the scheduler sends it."""
    saved, default = ({} if request.reset else kept(conn)), generated(period, admin)
    for field in ('subject', 'body'):
        if getattr(request, field) is None:
            continue
        value = clean(field, getattr(request, field))
        if value == default[field]:
            saved.pop(field, None)
        else:
            saved[field] = {'text': value, 'period': period, 'by': admin, 'at': store.now()}
    if saved:
        stmt = store.insert(store.workflow_settings).values(key=text_key(), value=json.dumps(saved, ensure_ascii=False))
        conn.execute(stmt.on_conflict_do_update(index_elements=['key'], set_={'value': stmt.excluded.value}))
    else:
        conn.execute(store.workflow_settings.delete().where(store.workflow_settings.c.key == text_key()))


def chosen(requested):
    to = recipients() if requested is None else requested
    if not to:
        raise HTTPException(422, 'Chưa chọn người nhận nào.')
    outside = [a for a in to if a not in {m['email'] for m in member_policy.active_members()}]
    if outside:
        raise HTTPException(422, 'Không phải thành viên đang nhận mail: ' + ', '.join(outside))
    return to


def reminder_payload(period, to, text):
    return {'kind':'group-reminder', 'recipients':to, 'subject':text['subject'], 'body':text['body'],
            'thread_key':thread_key(period), 'period':period, 'shared':True, 'attachments':[]}


def preview(period, request, admin):
    validate_period(period)
    to = chosen(request.recipients)
    with store.mutation() as conn:
        if request.reset or request.subject is not None or request.body is not None:
            keep(conn, period, request, admin)
        text = wording(conn, period, admin)
    # The token carries the text itself: what the admin sees is what is sent, even if someone edits the kept wording.
    token = signer().dumps({'period':period, 'admin':admin, 'requested':request.recipients, 'recipients':to, **text})
    return {'token':token, 'from':mailbox(), 'recipients':to, **text, 'edited':text != generated(period, admin)}


def enqueue(period, token, admin):
    import mailer
    try:
        approval = signer().loads(token, max_age=600)
    except BadData:
        raise HTTPException(410, 'Bản xem trước email hết hạn. Hãy xem trước lại.')
    if approval.get('period') != period or approval.get('admin') != admin:
        raise HTTPException(403, 'Bản xem trước không thuộc tài khoản hoặc tháng đang chọn.')
    if mailer.mode() != 'smtp':
        raise HTTPException(409, 'Đang ở chế độ xem trước email. Cần bật MAIL_MODE=smtp để gửi.')
    with store.mutation() as conn:
        to = chosen(approval['requested'])
        if to != approval['recipients']:
            raise HTTPException(409, 'Danh sách người nhận đã thay đổi. Hãy xem trước lại.')
        text = {'subject': approval['subject'], 'body': approval['body']}
        key = [mailbox(), period, 'reminder', to]
        if text != generated(period, admin):
            key.append([text['subject'], text['body']])   # the same people, another text, is another mail
        ident = 'report-mail-' + hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()
        existing = conn.execute(select(store.outbox.c.status).where(store.outbox.c.id == ident)).scalar_one_or_none()
        if existing is not None:
            return {'id':ident, 'duplicate':True, 'status':existing}
        payload = {**reminder_payload(period, to, text), 'created_by':admin}
        conn.execute(store.insert(store.outbox).values(id=ident,recipient=', '.join(to),payload=payload,
            status='pending',attempts=0,next_attempt=0))
    return {'id':ident, 'duplicate':False, 'status':'pending'}


def enqueue_automatic(period):
    """The reminder the scheduler sends, with the kept wording, in the month's thread. Never twice, and not when a
    reminder for this month already went out from the app (one that surely failed does not count)."""
    ident = 'monthly-reminder-' + hashlib.sha256(f'{mailbox()}:{period}'.encode()).hexdigest()
    with store.mutation() as conn:
        rows = conn.execute(select(store.outbox.c.id, store.outbox.c.status, store.outbox.c.payload).where(
            (store.outbox.c.id == ident) | store.outbox.c.id.like('report-mail-%'))).all()
        if any(row.id == ident or (row.status not in ('cancelled', 'failed') and row.payload.get('kind') == 'group-reminder'
                                   and row.payload.get('period') == period) for row in rows):
            return False
        to = recipients()
        if not to:
            return False
        payload = {**reminder_payload(period, to, wording(conn, period)), 'created_by':'scheduler'}
        conn.execute(store.insert(store.outbox).values(id=ident,recipient=', '.join(to),payload=payload,
            status='pending',attempts=0,next_attempt=0))
    return True
