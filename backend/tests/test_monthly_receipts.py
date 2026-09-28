"""Monthly acknowledgements and the saved Word preview share one source."""
from datetime import datetime, timezone
from email.message import EmailMessage

from sqlalchemy import select, update

from test_api import client, login  # Initializes the isolated test database first.
from imap_fetch import analyze
from models import Bundle
from test_confirmation import workflow
from test_monthly import scheduled, doc_text
import mailer
import monthly_receipts
import store


def monthly_message(sender='Chế Quang Huy <huycq@uit.edu.vn>', *, source='17'):
    msg = EmailMessage()
    msg['From'] = sender
    msg['Subject'] = 'Báo cáo tháng 09/2026'
    msg['Message-ID'] = '<monthly-report-2026@test.example>'
    msg.set_content('Đã: Hoàn thành bộ dữ liệu\nSẽ: Chuẩn bị seminar')
    stamp = datetime.now(timezone.utc).isoformat()
    event = analyze(msg.as_bytes(), f'imap:mmlab@uit.edu.vn:INBOX:123:{source}', stamp)
    report = event['report']
    assert report is not None and report['type'] == 'Báo cáo tháng'
    bundle = Bundle.model_validate({
        'schema_version': 'mmlab-imap-export/1', 'mailbox': 'mmlab@uit.edu.vn',
        'folder': 'INBOX', 'uid_validity': '123', 'generated_at': stamp,
        'summary': {'inbox_messages': 1, 'processed': 1, 'forwarded': 0,
                    'reports': 1, 'valid': int(report['isValid']),
                    'invalid': int(not report['isValid']), 'ignored': 0, 'review': 0, 'errors': 0},
        'reports': [report], 'review_candidates': [], 'errors': [],
    })
    return report, bundle


def activation(value):
    with store.mutation() as conn:
        conn.execute(update(store.workflow_settings).where(
            store.workflow_settings.c.key == monthly_receipts.activation_key()).values(value=value))


def test_member_monthly_reply_is_threaded_once_and_preview_is_safe(workflow, monkeypatch):
    activation('2000-01-01T00:00:00+00:00')
    report, bundle = monthly_message()
    assert report['memberId'] == 7
    store.ingest(bundle, workflow=True)
    with store.engine.connect() as conn:
        outgoing = dict(conn.execute(select(store.outbox)).mappings().one())
    assert outgoing['recipient'] == 'huycq@uit.edu.vn'
    assert outgoing['payload']['subject'] == 'Re: Báo cáo tháng 09/2026'
    assert outgoing['payload']['in_reply_to'] == '<monthly-report-2026@test.example>'
    assert outgoing['payload']['kind'] == 'monthly-receipt'
    assert 'Hoàn thành bộ dữ liệu' in outgoing['payload']['body']
    assert 'Chuẩn bị seminar' in outgoing['payload']['body']
    assert 'không cần xác nhận lại' in outgoing['payload']['body']
    store.ingest(bundle, workflow=True)
    with store.engine.connect() as conn:
        assert len(conn.execute(select(store.outbox.c.id)).all()) == 1
    calls = []
    mailer.dispatch(sender=lambda row: calls.append(row) or ('sent', None))
    assert calls == []  # Preview never sends.
    monkeypatch.setenv('MAIL_MODE', 'smtp')
    mailer.dispatch(sender=lambda row: calls.append(row) or ('sent', None))
    store.ingest(bundle, workflow=True)
    mailer.dispatch(sender=lambda row: calls.append(row) or ('sent', None))
    assert len(calls) == 1


def test_monthly_cutoff_import_and_unknown_sender_never_reply(workflow):
    activation('2099-01-01T00:00:00+00:00')
    _, bundle = monthly_message()
    store.ingest(bundle, workflow=True)
    with store.engine.connect() as conn:
        assert conn.execute(select(store.outbox.c.id)).first() is None
    activation('2000-01-01T00:00:00+00:00')
    store.ingest(bundle, workflow=False)
    _, unknown = monthly_message('student@gmail.com', source='18')
    store.ingest(unknown, workflow=True)
    with store.engine.connect() as conn:
        assert conn.execute(select(store.outbox.c.id)).first() is None


def test_admin_deletion_cancels_queued_monthly_reply(workflow):
    activation('2000-01-01T00:00:00+00:00')
    _, bundle = monthly_message()
    store.ingest(bundle, workflow=True)
    report = store.read_reports()[0][0]
    login(workflow)
    response = workflow.request('DELETE', '/api/reports/' + report['id'],
        json={'revision': 0}, headers={'Origin': 'http://testserver'})
    assert response.status_code == 200
    with store.engine.connect() as conn:
        assert conn.execute(select(store.outbox.c.status)).scalar_one() == 'cancelled'


def test_preview_uses_the_saved_sections_and_requires_admin(scheduled):
    assert scheduled.get('/api/monthly/2026-09/preview').status_code == 401
    login(scheduled)
    draft = scheduled.get('/api/monthly/2026-09').json()
    payload = {k: draft[k] for k in ('revision', 'strategyLabel', 'signatory')}
    payload['sections'] = {'a1': 'Hoàn thành nghiên cứu (Chế Quang Huy)',
                           'b1': 'NCS sẽ báo cáo chuyên đề 1 (Chế Quang Huy)'}
    saved = scheduled.put('/api/monthly/2026-09', json=payload,
                          headers={'Origin': 'http://testserver'}).json()
    preview = scheduled.get('/api/monthly/2026-09/preview').json()
    assert preview['revision'] == saved['revision']
    assert preview['school']['a1'] == preview['school']['a2']
    assert preview['school']['b1'] == preview['school']['b2']
    huy = next(m for m in preview['discussion'] if m['id'] == 7)
    assert huy['done'] == ['Hoàn thành nghiên cứu']
    assert huy['planned'] == ['NCS sẽ báo cáo chuyên đề 1']
    text = doc_text(scheduled.get('/api/monthly/2026-09/discussion.docx').content)
    assert huy['done'][0] in text and huy['planned'][0] in text
    school = doc_text(scheduled.get('/api/monthly/2026-09/school.docx').content)
    assert 'Hoàn thành nghiên cứu' not in preview['school']['a1']  # Generic research is discussion-only.
    assert preview['school']['b1'].splitlines()[0] in school
