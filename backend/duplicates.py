"""A second mail with the title of a report already stored: it is set aside, uncounted, and its sender is asked what it is.
Until someone answers the first report stands alone, so nothing is counted twice and nothing is lost."""
from email.utils import parseaddr
import hashlib

from fastapi import HTTPException
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import func, select, update

from mail_threading import reply_headers
from mmlab_pipeline.members import DIRECTORY
from paper_identity import counted, title_key
from settings import mailbox, secret
import store

KIND = 'duplicate-question'
MAX_AGE = 30 * 86400
OWNED = ('duplicateOf', 'duplicateStatus', 'duplicateDecidedAt', 'duplicateDecidedBy')
OUTCOMES = {'drop': 'dropped', 'keep': 'kept', 'replace': 'replaced'}


def serializer():
    return URLSafeTimedSerializer(secret('SESSION_KEY'), salt='mmlab-duplicate-v1')


def mail_id(report_id):
    return 'duplicate-' + hashlib.sha256(f'{mailbox()}:{report_id}'.encode()).hexdigest()


def link(report_id):
    from intake import public_base
    return public_base() + '/#duplicate=' + serializer().dumps({'report': report_id, 'mailbox': mailbox()})


def token_report(token):
    if len(token) > 1024:
        raise HTTPException(404, 'Link không hợp lệ.')
    try:
        payload = serializer().loads(token, max_age=MAX_AGE)
    except SignatureExpired:
        raise HTTPException(410, 'Link đã hết hạn. Nhờ admin xử lý giúp ở mục Mail trùng.')
    except BadSignature:
        raise HTTPException(404, 'Link không hợp lệ.')
    if not isinstance(payload, dict) or payload.get('mailbox') != mailbox():
        raise HTTPException(404, 'Link không hợp lệ.')
    return payload['report']


def person(report):
    member = next((m for m in DIRECTORY if m['id'] == report.get('memberId')), None)
    return member['name'] if member else parseaddr(report.get('sender') or '')[0] or 'Chưa rõ người gửi'


def sender_address(report):
    return parseaddr(report.get('sender') or report.get('submittedBy') or '')[1].lower()


def twin_of(conn, report):
    """The earliest report stored under this title. A mail with no title of its own (its subject stands in) proves nothing,
    and the same mail read again under a new mailbox number is not a second mail: nobody should be asked about all of those."""
    if report['type'] == 'Báo cáo tháng' or 'Title of Work' in report.get('missingFields', []):
        return None
    key = title_key(report['title'])
    if not key:
        return None
    rows = conn.execute(select(store.reports.c.payload).where(store.reports.c.mailbox == mailbox())).scalars().all()
    same = [r for r in rows if r['id'] != report['id'] and counted(r) and r['type'] == report['type'] and title_key(r['title']) == key]
    if any(report.get('messageId') and r.get('messageId') == report['messageId'] and r.get('sender') == report.get('sender') for r in same):
        return None
    return min(same, key=lambda r: (r['date'], r['id']), default=None)


def carry(report, existing):
    """A rescan of the mailbox rebuilds the report: what was decided about it stays."""
    for key in OWNED:
        if existing and key in existing:
            report[key] = existing[key]


def body(report, twin, url):
    def lines(r):
        details = ' · '.join(x for x in (r.get('venue'), r.get('ranking'), r.get('status')) if x)
        return [r['title'], *([details] if details else [])]
    day = '/'.join(reversed(twin['date'].split('-')))
    return '\n'.join(['Chào bạn,', '', 'Mail bạn vừa gửi trùng tên với một báo cáo đã có trên MMLab, nên chưa được tính vào KPI.', '',
                      f'Bản đã có (ngày {day}, {person(twin)}):', *lines(twin), '', 'Mail vừa nhận:', *lines(report), '',
                      'Bạn mở link này để chọn giữ bản nào (không cần đăng nhập, dùng được 30 ngày):', url, '',
                      'Nếu bạn không chọn, mail vừa nhận sẽ không được tính.', '', 'MMLab — Bot'])


def ask(conn, report, twin):
    recipient = report.get('replyRecipient')
    if not recipient:
        return  # Nobody to ask: an admin decides in the Mail trùng tab.
    try:
        url = link(report['id'])
    except ValueError:
        return
    payload = {**reply_headers(report), 'kind': KIND, 'report_id': report['id'], 'body': body(report, twin, url), 'link': url}
    conn.execute(store.insert(store.outbox).values(id=mail_id(report['id']), recipient=recipient, payload=payload, status='pending',
                                                   attempts=0, next_attempt=0).on_conflict_do_nothing(index_elements=['id']))


def hold(conn, report):
    """Set a new mail aside when its title is taken. Mail older than the automatic replies is left as it always was."""
    from intake import before_cutoff
    if before_cutoff(conn, report):
        return False
    twin = twin_of(conn, report)
    if twin is None:
        return False
    report.update(duplicateOf=twin['id'], duplicateStatus='pending')
    ask(conn, report, twin)
    return True


def load(conn, ident):
    return conn.execute(select(store.reports.c.payload).where(store.reports.c.id == ident, store.reports.c.mailbox == mailbox())).scalar_one_or_none()


def can_replace(report, twin):
    """A sender may swap only their own earlier report, and only while no admin has checked it."""
    from admin_reports import touched_by_admin
    address = sender_address(report)
    return bool(twin and counted(twin) and address and address == sender_address(twin) and not touched_by_admin(twin, address.split('@')[0]))


def card(report):
    return {**{key: report.get(key) or '' for key in ('title', 'type', 'date', 'authors', 'venue', 'ranking', 'status', 'role')}, 'person': person(report)}


def pair(report, twin):
    return {'id': report['id'], 'report': card(report), 'twin': card(twin) if twin and counted(twin) else None}


def view(token):
    with store.engine.connect() as conn:
        report = load(conn, token_report(token))
        if not report or not report.get('duplicateOf'):
            raise HTTPException(404, 'Không tìm thấy mail này.')
        twin = load(conn, report['duplicateOf'])
    return {**pair(report, twin), 'decision': report.get('duplicateStatus'), 'canReplace': can_replace(report, twin)}


def release(conn, report):
    """Now that it counts it gets what every paper gets: the receipt with its link to correct it."""
    from intake import register_paper
    if report['type'] != 'Paper':
        return
    row = register_paper(conn, report, allow_historical=True)
    if row:
        report.update(confirmationStatus=row['status'], intakeId=row['id'], receiptIssue='')


def resolve(ident, choice, actor=None, by_admin=False):
    from admin_reports import cancel_intakes
    with store.mutation() as conn:
        stored = load(conn, ident)
        if not stored or not stored.get('duplicateOf'):
            raise HTTPException(404, 'Không tìm thấy mail này.')
        if stored.get('duplicateStatus') != 'pending':
            raise HTTPException(409, 'Mail này đã được xử lý rồi.')
        report, twin = dict(stored), load(conn, stored['duplicateOf'])
        alive = twin is not None and counted(twin)
        actor = actor or sender_address(report).split('@')[0]
        stamp = store.now()
        if choice == 'replace':
            if not alive or not (by_admin or can_replace(report, twin)):
                raise HTTPException(403, 'Chỉ người gửi bản đã có mới thay được, và admin chưa kiểm tra bản đó.')
            twin = {**twin, 'deletedAt': stamp, 'deletedBy': actor, 'reportVersion': twin.get('reportVersion', 0) + 1}
            cancel_intakes(conn, twin['id'])
            conn.execute(update(store.reports).where(store.reports.c.id == twin['id']).values(payload=twin))
        report.update(duplicateStatus=OUTCOMES[choice], duplicateDecidedAt=stamp, duplicateDecidedBy=actor,
                      reportVersion=report.get('reportVersion', 0) + 1)
        if choice == 'drop':
            report.update(deletedAt=stamp, deletedBy=actor)   # still in Mail đã xóa, if it was the wrong choice
        else:
            release(conn, report)
        conn.execute(update(store.reports).where(store.reports.c.id == ident).values(payload=report))
        conn.execute(update(store.outbox).where(store.outbox.c.id == mail_id(ident), store.outbox.c.status.in_(['pending', 'retry']))
                     .values(status='cancelled', last_error='Đã xử lý trước khi gửi.'))
    return {'decision': report['duplicateStatus']}


def answer(token, choice):
    return resolve(token_report(token), choice)


def waiting():
    """What an admin sees in the Mail trùng tab, the latest mail first."""
    with store.engine.connect() as conn:
        rows = conn.execute(select(store.reports.c.payload).where(store.reports.c.mailbox == mailbox())).scalars().all()
    by_id = {r['id']: r for r in rows}
    held = [r for r in rows if r.get('duplicateStatus') == 'pending' and not r.get('deletedAt')]
    return [{**pair(r, by_id.get(r['duplicateOf'])), 'canReplace': bool(by_id.get(r['duplicateOf']) and counted(by_id[r['duplicateOf']]))}
            for r in sorted(held, key=lambda r: r.get('receivedAt') or r['date'], reverse=True)]


def waiting_count():
    with store.engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(store.reports).where(
            store.reports.c.mailbox == mailbox(), store.reports.c.payload['duplicateStatus'].as_string() == 'pending')).scalar_one()
