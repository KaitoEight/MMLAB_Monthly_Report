"""A second mail with a title already stored waits for a person; nothing is counted twice and nothing is lost."""
from datetime import datetime, timezone
from email.message import EmailMessage
from urllib.parse import parse_qs, urlsplit
import time
from unittest.mock import patch

from sqlalchemy import select, update
from imap_fetch import analyze
from models import Bundle
from test_confirmation import workflow, ORIGIN
from test_member_accounts import sign_in
from test_api import login
import duplicates
import mailer
import monthly_service
import store

HUY = 'Huy Che <huycq@uit.edu.vn>'
THIN = 'Thin Dang <thindv@uit.edu.vn>'
TITLE = 'A study of duplicated mail handling'


def paper_body(title=TITLE, venue='SoICT 2026', ranking='C-Unranked', authors='Huy Che, Thin Dang', kind='Paper'):
    return (f'Type of Report: {kind}\nTitle of Work: {title}\nAll authors: {authors}\nVenue: {venue}\nRole: Co-author\n'
            f'Index: Scopus\nRanking: {ranking}')


def receive(uid, body=None, sender=HUY, subject='Fwd: Notification', stamp=None, workflow=True, message_id=None, extra=None):
    message = EmailMessage()
    message['From'] = sender
    message['Subject'] = subject
    message['Message-ID'] = message_id or f'<mail-{uid}@test.example>'
    message.set_content((body or paper_body()) + '\n---------- Forwarded message ---------\nFrom: Program <committee@conf.example>\nDecision: Accept')
    stamp = stamp or datetime.now(timezone.utc).isoformat()
    source = f'imap:mmlab@uit.edu.vn:INBOX:123:{uid}'
    report = analyze(message.as_bytes(), source, stamp)['report']
    assert report is not None
    report.update(extra or {})
    store.ingest(Bundle.model_validate({'schema_version': 'mmlab-imap-export/1', 'mailbox': 'mmlab@uit.edu.vn', 'folder': 'INBOX', 'uid_validity': '123',
                                        'generated_at': stamp, 'summary': {'inbox_messages': 1, 'processed': 1, 'forwarded': int(report['forwarded']),
                                        'reports': 1, 'valid': int(report['isValid']), 'invalid': int(not report['isValid']), 'ignored': 0, 'review': 0, 'errors': 0},
                                        'reports': [report], 'review_candidates': [], 'errors': []}), workflow=workflow)
    return store.hashlib.sha256(source.encode()).hexdigest()


def stored(uid_hash):
    with store.engine.connect() as conn:
        return conn.execute(select(store.reports.c.payload).where(store.reports.c.id == 'imap-' + uid_hash)).scalar_one()


def question_rows():
    with store.engine.connect() as conn:
        return [dict(r) for r in conn.execute(select(store.outbox)).mappings() if r['payload'].get('kind') == duplicates.KIND]


def token_of(row):
    return parse_qs(urlsplit(row['payload']['link']).fragment)['duplicate'][0]


def headers(token):
    return {'Authorization': 'Bearer ' + token, 'Origin': ORIGIN}


def titles():
    return [r['title'] for r in store.read_reports()[0]]


def test_second_mail_waits_uncounted_and_its_sender_is_asked(workflow):
    first = receive(1)
    second = receive(2)
    assert stored(first).get('duplicateStatus') is None
    held = stored(second)
    assert held['duplicateStatus'] == 'pending' and held['duplicateOf'] == stored(first)['id']
    assert titles() == [TITLE]                                                          # the dashboard, the sheet
    rows = question_rows()
    assert len(rows) == 1 and rows[0]['recipient'] == 'huycq@uit.edu.vn'
    assert rows[0]['payload']['in_reply_to'] == '<mail-2@test.example>'                 # a reply in the sender's own thread
    assert 'trùng tên' in rows[0]['payload']['body'] and '#duplicate=' in rows[0]['payload']['body']
    with store.engine.connect() as conn:
        paper_mail = conn.execute(select(store.intakes.c.report_id)).scalars().all()
    assert paper_mail == [stored(first)['id']]                                          # no receipt for a mail that does not count yet
    login(workflow)
    assert workflow.get('/api/reports').json()['duplicatesPending'] == 1
    assert [p['id'] for p in workflow.get('/api/reports/duplicates').json()['pairs']] == [held['id']]
    period = held['date'][:7]
    assert workflow.get('/api/monthly/' + period).json()['records'] == 1


def test_a_title_in_other_words_of_case_and_punctuation_is_the_same_title(workflow):
    receive(1)
    receive(2, paper_body(title=TITLE.upper() + '.', venue='Another venue name'))       # the same paper, typed differently
    assert len(titles()) == 1 and len(question_rows()) == 1


def test_different_titles_and_different_kinds_do_not_wait(workflow):
    receive(1)
    receive(2, paper_body(title='Another paper about something else'))
    receive(3, 'Type of Report: Seminar\nTitle of Work: ' + TITLE)
    assert len(titles()) == 3 and not question_rows()


def test_mail_with_no_title_of_its_own_proves_nothing(workflow):
    body = 'Type of Report: Paper\nAll authors: Huy Che\nVenue: X 2026\nRole: Co-author\nIndex: Scopus\nRanking: C'
    receive(1, body, subject='Fwd: Your Submission')
    receive(2, body, subject='Fwd: Your Submission')
    assert len(titles()) == 2 and not question_rows()


def test_mail_from_before_automatic_replies_stays_as_it_always_was(workflow, monkeypatch):
    monkeypatch.setenv('AUTO_REPLY_SINCE', '2999-01-01T00:00:00+00:00')
    receive(1)
    receive(2)
    assert len(titles()) == 2 and not question_rows()


def test_drop_keeps_the_first_and_the_mail_can_be_restored(workflow):
    first, second = receive(1), receive(2)
    token = token_of(question_rows()[0])
    question = workflow.get('/api/duplicate-confirm', headers=headers(token)).json()
    assert question['decision'] == 'pending' and question['twin']['title'] == TITLE and question['canReplace']
    assert workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'drop'}).json() == {'decision': 'dropped'}
    assert stored(second)['deletedBy'] == 'huycq' and stored(first).get('deletedAt') is None
    assert titles() == [TITLE]
    login(workflow)
    assert [r['id'] for r in workflow.get('/api/reports/deleted').json()['reports']] == [stored(second)['id']]
    restored = workflow.post('/api/reports/' + stored(second)['id'] + '/restore', headers={'Origin': ORIGIN}, json={'revision': stored(second)['reportVersion']})
    assert restored.status_code == 200 and len(titles()) == 2


def test_keep_counts_both_and_sends_the_usual_receipt(workflow):
    receive(1)
    second = receive(2)
    token = token_of(question_rows()[0])
    assert workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'keep'}).json() == {'decision': 'kept'}
    assert len(titles()) == 2 and stored(second)['intakeId']
    with store.engine.connect() as conn:
        assert len(conn.execute(select(store.intakes)).all()) == 2
    assert workflow.get('/api/duplicate-confirm', headers=headers(token)).json()['decision'] == 'kept'
    assert workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'drop'}).status_code == 409


def test_replace_swaps_the_sender_s_own_report(workflow):
    first, second = receive(1, paper_body(ranking='C')), receive(2, paper_body(ranking='B'))
    token = token_of(question_rows()[0])
    assert workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'replace'}).json() == {'decision': 'replaced'}
    assert stored(first)['deletedAt'] and stored(second).get('deletedAt') is None
    assert [r['ranking'] for r in store.read_reports()[0]] == ['B']
    with store.engine.connect() as conn:                                               # the old report's edit link is dead
        states = dict(conn.execute(select(store.intakes.c.report_id, store.intakes.c.status)).all())
    assert states[stored(first)['id']] == 'cancelled' and states[stored(second)['id']] == 'pending'


def test_a_co_author_cannot_swap_someone_else_s_report_but_an_admin_can(workflow):
    first, second = receive(1, sender=THIN), receive(2, sender=HUY)
    token = token_of(question_rows()[0])
    question = workflow.get('/api/duplicate-confirm', headers=headers(token)).json()
    assert not question['canReplace'] and question['twin']['person'] == 'Đặng Văn Thìn'
    assert workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'replace'}).status_code == 403
    assert stored(first).get('deletedAt') is None and stored(second)['duplicateStatus'] == 'pending'
    login(workflow)
    assert workflow.post('/api/reports/' + stored(second)['id'] + '/duplicate', headers={'Origin': ORIGIN}, json={'choice': 'replace'}).status_code == 200
    assert stored(first)['deletedBy'] == 'admin'


def test_the_answer_from_an_admin_cancels_the_question_still_in_the_queue(workflow):
    receive(1)
    second = receive(2)
    login(workflow)
    assert workflow.post('/api/reports/' + stored(second)['id'] + '/duplicate', headers={'Origin': ORIGIN}, json={'choice': 'keep'}).status_code == 200
    assert question_rows()[0]['status'] == 'cancelled'


def test_only_admins_see_or_answer_the_tab(workflow):
    receive(1)
    second = receive(2)
    assert workflow.get('/api/reports/duplicates').status_code == 401
    sign_in(workflow, 'huycq')
    assert workflow.get('/api/reports/duplicates').status_code == 403
    assert workflow.post('/api/reports/' + stored(second)['id'] + '/duplicate', headers={'Origin': ORIGIN}, json={'choice': 'drop'}).status_code == 403
    assert all(r['id'] != stored(second)['id'] for r in workflow.get('/api/reports').json()['reports'])


def test_a_rescan_keeps_what_was_decided_and_never_asks_twice(workflow):
    receive(1)
    second = receive(2)
    receive(2)                                                                         # the mailbox is read again
    assert stored(second)['duplicateStatus'] == 'pending' and len(question_rows()) == 1
    token = token_of(question_rows()[0])
    workflow.post('/api/duplicate-confirm', headers=headers(token), json={'choice': 'keep'})
    receive(2)
    assert stored(second)['duplicateStatus'] == 'kept' and len(titles()) == 2


def test_a_dropped_mail_stays_dropped_after_a_rescan(workflow):
    receive(1)
    second = receive(2)
    workflow.post('/api/duplicate-confirm', headers=headers(token_of(question_rows()[0])), json={'choice': 'drop'})
    receive(2)
    assert stored(second)['deletedAt'] and len(titles()) == 1


def test_imported_json_cannot_forge_the_marks(workflow):
    report = stored(receive(1, workflow=False, extra={'duplicateOf': 'x', 'duplicateStatus': 'pending'}))
    assert 'duplicateStatus' not in report and 'duplicateOf' not in report and titles() == [TITLE]


def test_the_same_mail_under_a_new_mailbox_number_is_not_a_second_mail(workflow):
    receive(1, message_id='<same@test.example>')
    receive(2, message_id='<same@test.example>')
    assert titles() == [TITLE] and not question_rows()                               # as before: one report, nobody asked
    receive(3, 'Type of Report: Seminar\nTitle of Work: Seminar giống nhau', message_id='<seminar@test.example>')
    receive(4, 'Type of Report: Seminar\nTitle of Work: Seminar giống nhau', message_id='<seminar@test.example>')
    assert not question_rows()


def test_link_is_refused_when_tampered_expired_or_from_another_origin(workflow):
    receive(1)
    receive(2)
    token = token_of(question_rows()[0])
    assert workflow.get('/api/duplicate-confirm', headers=headers(token + 'x')).status_code == 404
    assert workflow.get('/api/duplicate-confirm').status_code == 404
    with patch('itsdangerous.timed.TimestampSigner.get_timestamp', return_value=int(time.time()) - 31 * 86400):
        old = duplicates.serializer().dumps({'report': 'x', 'mailbox': 'mmlab@uit.edu.vn'})
    assert workflow.get('/api/duplicate-confirm', headers=headers(old)).status_code == 410
    assert workflow.post('/api/duplicate-confirm', headers={'Authorization': 'Bearer ' + token, 'Origin': 'https://evil.test'}, json={'choice': 'drop'}).status_code == 403


def test_a_mail_nobody_can_reply_to_still_waits_for_an_admin(workflow):
    receive(1)
    second = receive(2, sender='No Reply <noreply@conf.example>')
    assert stored(second)['duplicateStatus'] == 'pending' and not question_rows()
    login(workflow)
    assert len(workflow.get('/api/reports/duplicates').json()['pairs']) == 1


def test_when_the_first_report_is_gone_only_keeping_makes_sense(workflow):
    first, second = receive(1), receive(2)
    login(workflow)
    revision = stored(first).get('reportVersion', 0)
    assert workflow.request('DELETE', '/api/reports/' + stored(first)['id'], headers={'Origin': ORIGIN}, json={'revision': revision}).status_code == 200
    pair = workflow.get('/api/reports/duplicates').json()['pairs'][0]
    assert pair['twin'] is None and not pair['canReplace']
    assert workflow.post('/api/reports/' + stored(second)['id'] + '/duplicate', headers={'Origin': ORIGIN}, json={'choice': 'replace'}).status_code == 403
    assert workflow.post('/api/reports/' + stored(second)['id'] + '/duplicate', headers={'Origin': ORIGIN}, json={'choice': 'keep'}).status_code == 200
    assert titles() == [TITLE]


def test_the_question_is_sent_by_the_normal_queue_without_the_manual_link_footer(workflow, monkeypatch):
    receive(1)
    receive(2)
    monkeypatch.setenv('MAIL_MODE', 'smtp')
    sent = []
    with store.mutation() as conn:   # only the question: the first paper's receipt is not what this test is about
        conn.execute(update(store.outbox).where(store.outbox.c.id != question_rows()[0]['id']).values(status='sent'))
    mailer.dispatch(lambda row: sent.append(row) or ('sent', None))
    assert [row['payload']['kind'] for row in sent] == [duplicates.KIND] and question_rows()[0]['status'] == 'sent'
    captured = {}

    class SMTP:
        def __init__(self, *args, **kwargs): pass
        def login(self, *args): pass
        def send_message(self, message, **kwargs): captured['body'] = message.get_body(preferencelist=('plain',)).get_content()
        def quit(self): pass
    monkeypatch.setattr(mailer.smtplib, 'SMTP_SSL', SMTP)
    assert mailer.deliver(sent[0])[0] == 'sent'
    assert '#duplicate=' in captured['body'] and '#submit=' not in captured['body']
