"""One in-thread acknowledgement per newly received member monthly report."""
from datetime import datetime
import hashlib

from sqlalchemy import select, update

from mail_threading import reply_headers
from mmlab_pipeline.members import DIRECTORY
from settings import mailbox
import store
import member_policy
from manual_submission import decorate

def members():
    return {member['id']: member for member in DIRECTORY}


def activation_key():
    return 'monthly_receipt_since:' + mailbox()


def _ident(report):
    source = report.get('messageId') or report['sourceId']
    seed = '\n'.join(('monthly-receipt-v1', mailbox(), report['replyRecipient'].lower(), source))
    return hashlib.sha256(seed.encode()).hexdigest()


def _lines(tasks):
    if not tasks:
        return ['Chưa cung cấp.']
    if isinstance(tasks, str):
        tasks = tasks.splitlines()
    result = []
    for task in tasks:
        if isinstance(task, dict):
            date = str(task.get('date') or '').strip()
            content = str(task.get('content') or '').strip()
            value = (date + ': ' if date else '') + content
        else:
            value = str(task).strip()
        if value:
            result.append('- ' + value)
    return result or ['Chưa cung cấp.']


def mail_content(report):
    period = report.get('reportPeriod') or report['date'][:7]
    label = f'{period[5:]}/{period[:4]}'
    name = members()[report['memberId']]['name']
    tasks = report.get('monthlyTasks') or {}
    lines = [
        'Chào bạn,', '',
        f'MMLab đã nhận báo cáo công tác tháng {label} của {name}, bạn không cần xác nhận lại.', '',
        'Đã thực hiện:', *_lines(tasks.get('done')), '',
        'Sẽ thực hiện:', *_lines(tasks.get('planned')), '',
        'Nếu nội dung cần sửa, vui lòng liên hệ quản trị MMLab.', '',
        'MMLab — Bot',
    ]
    return {**reply_headers(report), 'body': decorate('\n'.join(lines), report.get('replyRecipient','')), 'kind': 'monthly-receipt'}


def register(conn, report):
    if (report.get('type') != 'Báo cáo tháng' or not report.get('mailWorkflowSource')
            or report.get('deletedAt') or report.get('memberId') not in members()
            or not report.get('replyRecipient') or not member_policy.mail_allowed(report['replyRecipient'])):
        return None
    received = report.get('receivedAt')
    activation = conn.execute(select(store.workflow_settings.c.value).where(
        store.workflow_settings.c.key == activation_key())).scalar_one()
    if not received or datetime.fromisoformat(received) < datetime.fromisoformat(activation):
        return None
    ident = _ident(report)
    conn.execute(store.insert(store.outbox).values(
        id=ident, recipient=report['replyRecipient'], payload=mail_content(report),
        status='pending', attempts=0, next_attempt=0,
    ).on_conflict_do_nothing(index_elements=['id']))
    report['monthlyReceiptId'] = ident
    return ident


def revise(conn, report):
    ident = report.get('monthlyReceiptId')
    if not ident:
        return
    if report.get('type') != 'Báo cáo tháng' or report.get('deletedAt') or report.get('memberId') not in members():
        conn.execute(update(store.outbox).where(store.outbox.c.id == ident,
            store.outbox.c.status.in_(['pending', 'retry'])).values(
                status='cancelled', last_error='Báo cáo đã được admin thay đổi hoặc xóa.'))
    else:
        conn.execute(update(store.outbox).where(store.outbox.c.id == ident,
            store.outbox.c.status.in_(['pending', 'retry'])).values(payload=mail_content(report)))
