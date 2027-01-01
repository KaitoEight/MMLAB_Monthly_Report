import base64
import json
import time
from datetime import datetime
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_api import client, login, bundle
from test_member_accounts import sign_in, ORIGIN
from test_monthly import scheduled, paper, doc_text
from monthly_report import compose, docx_bytes, VN
from discussion_report import by_member
from school_statistics import summarize
from school_form import form_sections
import member_policy
import manual_submission as manual
import monthly_service
import mailer
import intake
import store


@pytest.fixture
def paused(monkeypatch):
    monkeypatch.delenv('MEMBER_PAUSES_JSON', raising=False)
    monkeypatch.setenv('PUBLIC_BASE_URL', 'https://lab.example/reporter')
    monkeypatch.setattr(member_policy, 'current_period', lambda: '2026-09')


def seed(row):
    with store.mutation() as conn:
        conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))


def token(member=2):
    return manual.member_link(member).split('#submit=')[1]


def fields(**updates):
    return {'submissionId': str(uuid4()), 'date': '2026-09-24',
            'title': 'Manual paper not available as forwarded email',
            'authors': 'Duy Dang Phu, Thìn Đặng Văn', 'venue': 'ArabicNLP 2026',
            'status': 'Accepted', 'role': 'Co-author', 'index': 'Scopus', 'ranking': 'C-Unranked', **updates}


def submit(c, value, tok=None):
    return c.post('/api/manual-papers', headers={**ORIGIN, 'Authorization': 'Bearer ' + (tok or token())}, json=value)


def test_pause_keeps_roster_history_and_coauthors(paused):
    huy = paper(memberId=7, memberIds=[7])
    both = paper(id='shared', title='Shared publication in lab', memberIds=[7, 2])
    report = compose([huy, both], '2026-09')
    assert huy['title'] not in report['sections']['a1']
    assert both['title'] in report['sections']['a1']
    assert 'Đặng Văn Thìn' in report['sections']['a1'] and 'Chế Quang Huy' not in report['sections']['a1']
    assert summarize(report)['metrics']['paper']['scopus'] == 1
    assert len(by_member(report)) == 11 and all(m['id'] != 7 for m in by_member(report))
    assert 'Chế Quang Huy' not in doc_text(docx_bytes(report, 'discussion'))
    assert '01 bài báo hội nghị' in form_sections(report)['a1']
    past = compose([{**huy, 'date': '2026-07-10'}], '2026-07')
    assert 'Chế Quang Huy' in past['sections']['a1'] and len(by_member(past)) == 12
    assert len(manual.DIRECTORY) == 12 and member_policy.active(7, '2026-08')


def test_pause_filters_saved_manual_bodies_and_year_history(paused):
    report = compose([], '2026-09')
    report['sections']['a1'] = 'Đề tài nghiên cứu:\nNghiệm thu 2 đề tài D1 (Chế Quang Huy)\nNghiệm thu 1 đề tài C (Đặng Văn Thìn)'
    assert all(x['count'] == 1 for x in summarize(report)['metrics']['a'])
    assert '02' not in form_sections(report)['a1']
    seed_rows = [paper(id='aug', date='2026-08-10'), paper(id='sept', date='2026-09-10', title='Paused work')]
    report = compose(seed_rows, '2026-10'); report['paperScope'] = 'year'
    assert summarize(report)['metrics']['paper']['scopus'] == 1


def test_resume_window_preserves_absent_months(paused, monkeypatch):
    monkeypatch.setenv('MEMBER_PAUSES_JSON', json.dumps({'7': {'from': '2026-09', 'until': '2026-11'}}))
    assert not member_policy.active(7, '2026-11') and member_policy.active(7, '2026-12')
    assert not member_policy.active(7, '2026-09')


def test_roster_login_and_api_records_remain_available(client, paused):
    seed(paper(memberId=7, memberIds=[7]))
    assert sign_in(client, 'huycq').status_code == 200
    response = client.get('/api/reports').json()
    assert response['reports'][0]['memberIds'] == [7]
    assert response['reports'][0]['kpiMemberIds'] == []
    assert response['reports'][0]['kpiEligible'] is False
    assert any(m['id'] == 7 and m['paused'] for m in response['memberPolicies'])
    assert len(response['memberPolicies']) == 12


def test_scheduler_omits_paused_and_cancels_already_queued(scheduled, paused, monkeypatch):
    # Reproduce a batch created before a leave was configured.
    monkeypatch.setenv('MEMBER_PAUSES_JSON', '{}')
    assert monthly_service.enqueue_due(datetime(2026, 9, 28, 9, tzinfo=VN))
    monkeypatch.delenv('MEMBER_PAUSES_JSON')
    monkeypatch.setenv('MAIL_MODE', 'smtp')
    calls=[]
    monthly_service.dispatch(sender=lambda row: calls.append(row['payload']['recipients']) or ('sent', None))
    assert len(calls) == 1 and len(calls[0]) == 11 and 'huycq@uit.edu.vn' not in calls[0]
    assert len(monthly_service.schedule_info()['recipients']) == 11
    with store.engine.connect() as conn:
        sent = conn.execute(select(monthly_service.deliveries.c.recipient)).scalar_one()
    assert 'huycq@uit.edu.vn' not in sent


def test_new_batch_has_eleven_members(scheduled, paused):
    assert monthly_service.enqueue_due(datetime(2026, 9, 28, 9, tzinfo=VN))
    with store.engine.connect() as conn:
        recipients=conn.execute(select(monthly_service.deliveries.c.recipient)).scalars().all()
    assert len(recipients)==1 and len(recipients[0].split(', '))==11 and 'huycq@uit.edu.vn' not in recipients[0]


def test_no_smtp_or_receipt_for_paused_member(client, paused):
    with patch.object(mailer.smtplib, 'SMTP_SSL') as smtp:
        assert mailer.deliver({'recipient': 'huycq@uit.edu.vn'})[0] == 'cancelled'
        smtp.assert_not_called()
    with store.engine.connect() as conn:
        reason = intake.receipt_block_reason(conn, paper(replyRecipient='huycq@uit.edu.vn'), include_cutoff=False)
    assert 'tạm vắng' in reason


def test_admin_and_member_link_permissions(client, paused):
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId':2}).status_code == 401
    sign_in(client, 'thindv')
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId':1}).status_code == 403
    own = client.post('/api/manual-links', headers=ORIGIN, json={'memberId':2})
    assert own.status_code == 200 and '#submit=' in own.json()['link']
    login(client)
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId':2}).status_code == 200
    assert client.post('/api/manual-links', headers=ORIGIN, json={'memberId':7}).status_code == 403


def test_public_form_expiry_tamper_mailbox_and_author_scope(client, paused, monkeypatch):
    tok = token()
    assert client.get('/api/manual-papers', headers={'Authorization':'Bearer '+tok}).json()['member']['id'] == 2
    assert client.get('/api/manual-papers').status_code == 404
    assert client.get('/api/manual-papers', headers={'Authorization':'Bearer '+tok+'tamper'}).status_code == 404
    with patch('itsdangerous.timed.TimestampSigner.get_timestamp', return_value=int(time.time())-31*86400):
        expired = token()
    assert client.get('/api/manual-papers', headers={'Authorization':'Bearer '+expired}).status_code == 410
    assert submit(client, fields(authors='Vinh-Tiep Nguyen'), tok).status_code == 422
    assert submit(client, {**fields(), 'memberId':1}, tok).status_code == 422
    assert client.post('/api/manual-papers', headers={'Authorization':'Bearer '+tok,'Origin':'https://evil.test'}, json=fields()).status_code == 403
    monkeypatch.setenv('GMAIL_MAILBOX', 'another@uit.edu.vn')
    assert client.get('/api/manual-papers', headers={'Authorization':'Bearer '+tok}).status_code == 404


def test_manual_save_idempotency_gmail_rescan_and_monthly_output(scheduled, paused):
    value = fields()
    first = submit(scheduled, value)
    assert first.status_code == 200, first.text
    ident = first.json()['id']
    assert not first.json()['duplicate']
    assert submit(scheduled, value).json()['duplicate']
    assert submit(scheduled, fields(title=value['title'].upper()+'.',venue='ArabicNLP2026')).json()['duplicate']
    store.ingest(__import__('models').Bundle.model_validate(bundle()))
    login(scheduled)
    data = scheduled.get('/api/reports').json()['reports']
    record = next(r for r in data if r['id']==ident)
    assert record['source']=='manual' and record['memberIds']==[2]
    assert record['date']=='2026-09-24' and record['approvalStatus']=='approved'
    assert not record['forwarded'] and not record.get('mailWorkflowSource')
    assert len([r for r in data if r['id']==ident])==1
    monthly=scheduled.get('/api/monthly/2026-09').json()
    assert value['title'] in monthly['sections']['a1']
    assert value['title'] in doc_text(scheduled.get('/api/monthly/2026-09/discussion.docx').content)
    # The owner can edit a manually submitted paper through the normal member path.
    sign_in(scheduled,'thindv')
    changed=scheduled.put('/api/reports/'+ident+'/mine',headers=ORIGIN,json={'revision':0,'venue':'Updated venue'})
    assert changed.status_code==200,changed.text
    sign_in(scheduled,'danhnt')
    assert scheduled.put('/api/reports/'+ident+'/mine',headers=ORIGIN,json={'revision':1,'venue':'spoof'}).status_code==403


def test_missing_index_and_rank_are_not_invented(client, paused):
    result=submit(client,fields(index='',ranking='',role=''))
    assert result.status_code==200 and result.json()['warnings']
    with store.engine.connect() as conn:
        record=conn.execute(select(store.reports.c.payload).where(store.reports.c.id==result.json()['id'])).scalar_one()
    assert record['ranking']=='' and record['index']=='' and not record['isValid']
    assert 'Ranking' in record['missingFields']


def test_existing_forwarded_work_is_not_added_again(client, paused):
    value=fields()
    seed(paper(title=value['title'],venue=value['venue'],memberIds=[2],memberId=2))
    result=submit(client,value)
    assert result.json()['duplicate'] and result.json()['id']=='one'


def test_mail_links_are_recipient_specific_not_display_name(client, paused):
    body=manual.decorate('Thông báo','thindv@uit.edu.vn')
    tok=body.split('#submit=')[1].splitlines()[0]
    assert manual.token_member(tok)['id']==2
    assert manual.decorate(body,'thindv@uit.edu.vn')==body
    assert '#submit=' not in manual.decorate('Thông báo','Thin Dang <outside@gmail.com>')
    assert '#submit=' not in manual.decorate('Thông báo','huycq@uit.edu.vn')


def test_smtp_contains_personal_submission_link(client, paused, monkeypatch):
    captured={}
    class SMTP:
        def __init__(self,*args,**kwargs):pass
        def login(self,*args):pass
        def send_message(self,message,**kwargs):captured['body']=message.get_body(preferencelist=('plain',)).get_content()
        def quit(self):pass
    monkeypatch.setattr(mailer.smtplib,'SMTP_SSL',SMTP)
    result=mailer.deliver({'id':'test-only','recipient':'thindv@uit.edu.vn','payload':{'subject':'Monthly report','body':'Nội dung'}})
    assert result[0]=='sent' and '#submit=' in captured['body']
    tok=captured['body'].split('#submit=')[1].splitlines()[0]
    assert manual.token_member(tok)['id']==2


def test_later_gmail_forward_of_manual_paper_is_counted_once(scheduled, paused):
    value=fields()
    assert submit(scheduled,value).status_code==200
    seed(paper(id='later-forward',title=value['title']+'.',venue='ArabicNLP2026',memberIds=[2],memberId=2))
    login(scheduled)
    report=scheduled.get('/api/monthly/2026-09').json()
    assert report['schoolSummary']['metrics']['paper']['scopus']==1
    assert report['sections']['a1'].count(value['title'])==1
