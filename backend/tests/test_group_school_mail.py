import base64
import json
from datetime import datetime
from unittest.mock import patch
import pytest
from sqlalchemy import select, update
from test_api import client, login
from test_monthly import scheduled, paper, doc_text
import store
import mailer
import monthly_service as monthly
import report_mailing as mails
import member_policy
from monthly_report import VN, compose, docx_bytes
from school_statistics import summarize
from school_form import form_sections

HEADERS={'Origin':'http://testserver'}
PERIOD='2026-09'

@pytest.fixture
def context(scheduled,monkeypatch):
    monkeypatch.delenv('MEMBER_PAUSES_JSON')
    monkeypatch.setenv('PUBLIC_BASE_URL','https://reports.example.test/reporter')
    with store.mutation() as conn:
        conn.execute(store.outbox.delete())
        conn.execute(store.workflow_settings.delete().where(store.workflow_settings.c.key.like('mail-thread:%')))
        conn.execute(store.workflow_settings.delete().where(store.workflow_settings.c.key.like('reminder_text:%')))
    login(scheduled)
    return scheduled


def draft(c):return c.get(f'/api/monthly/{PERIOD}').json()


def preview(c,kind='reminder',recipients=None):
    body={'kind':kind,'revision':draft(c)['revision']}
    if recipients is not None:body['recipients']=recipients
    return c.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json=body)


def send(c,token):return c.post(f'/api/monthly/{PERIOD}/mail-send',headers=HEADERS,json={'token':token})


def test_one_group_envelope_eleven_recipients_two_attachments_and_no_private_link(context,monkeypatch):
    monthly.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    monkeypatch.setenv('MAIL_MODE','smtp');monkeypatch.setenv('MMLAB_APP_PASSWORD','test-only')
    captured=[]
    class SMTP:
        def __init__(self,*a,**kw):pass
        def login(self,*a):pass
        def send_message(self,message,from_addr,to_addrs):captured.append((message,to_addrs));return {}
        def quit(self):pass
    with patch.object(mailer.smtplib,'SMTP_SSL',SMTP):
        monthly.dispatch(sender=mailer.deliver);monthly.dispatch(sender=mailer.deliver)
    assert len(captured)==1
    message,to=captured[0]
    assert len(to)==11 and 'huycq@uit.edu.vn' not in to
    assert len(message['To'].addresses)==11 and str(message['Reply-To'])==store.mailbox()
    assert '#submit=' not in message.get_body().get_content()
    assert len(list(message.iter_attachments()))==2
    for attachment in message.iter_attachments():
        assert 'Chế Quang Huy' not in doc_text(attachment.get_payload(decode=True))


def test_preview_never_queues_and_preview_mode_never_sends(context):
    p=preview(context).json()
    assert len(p['recipients'])==11
    with store.engine.connect() as conn:assert not conn.execute(select(store.outbox)).all()
    assert send(context,p['token']).status_code==409
    with store.engine.connect() as conn:assert not conn.execute(select(store.outbox)).all()


def test_reminder_and_digest_share_subject_and_rfc_thread(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp')
    p=preview(context).json();r=send(context,p['token']);assert r.status_code==202,r.text
    assert send(context,p['token']).json()['duplicate']
    calls=[];mailer.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    assert len(calls)==1 and calls[0]['payload']['kind']=='group-reminder'
    first=calls[0]['payload']
    assert 'in_reply_to' not in first and '#submit=' not in first['body']
    monthly.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    monthly.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    last=calls[1]['payload']
    assert last['in_reply_to']==first['message_id']
    assert first['message_id'] in last['references']
    assert last['subject']=='Re: '+first['subject']
    assert set(last['recipients'])==set(first['recipients'])


def test_recipient_header_injection_is_rejected(context):
    assert preview(context,recipients=['thindv@uit.edu.vn\r\nBcc: hidden@example.test']).status_code==422
    assert preview(context,recipients=['huycq@uit.edu.vn']).status_code==422                   # a member who is away


def test_report_edit_does_not_block_reminder_but_other_admin_and_broken_token_do(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp');p=preview(context).json()
    report=draft(context)
    body={k:report[k] for k in ('revision','strategyLabel','signatory','sections')};body['sections']['b1']='Nộp 2 bài báo hội nghị'
    assert context.put(f'/api/monthly/{PERIOD}',headers=HEADERS,json=body).status_code==200
    stale=context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={'kind':'reminder','revision':0,'body':'Nhắc gửi báo cáo.'})
    assert stale.status_code==200                                                   # the reminder takes nothing from the report
    with pytest.raises(Exception) as error:mails.enqueue(PERIOD,p['token'],'tiepnv')
    assert error.value.status_code==403
    assert send(context,p['token']+'broken').status_code==410
    assert send(context,p['token']).status_code==202


def test_member_cannot_preview_or_send_mail(context):
    context.post('/api/logout',headers=HEADERS)
    assert context.post('/api/login',headers=HEADERS,json={'username':'vund','password':'mmlab'}).status_code==200
    assert preview(context).status_code==403
    assert send(context,'x'*20).status_code==403
    assert context.post(f'/api/monthly/{PERIOD}/mail-preview',json={'kind':'reminder','revision':0}).status_code==403


def test_queued_recipients_filtered_again_when_policy_changes(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp');p=preview(context).json();send(context,p['token'])
    monkeypatch.setenv('MEMBER_PAUSES_JSON',json.dumps({'7':{'from':'2026-09','until':None},'2':{'from':'2026-09','until':None}}))
    calls=[];mailer.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    assert len(calls)==1 and len(calls[0]['payload']['recipients'])==10
    assert 'thindv@uit.edu.vn' not in calls[0]['payload']['recipients']


def test_partial_smtp_refusal_is_held_without_group_retry(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp');monkeypatch.setenv('MMLAB_APP_PASSWORD','test-only')
    send(context,preview(context).json()['token']);captured=[]
    class SMTP:
        def __init__(self,*a,**kw):pass
        def login(self,*a):pass
        def send_message(self,message,from_addr,to_addrs):captured.append(to_addrs);return {to_addrs[0]:(550,b'no')}
        def quit(self):pass
    with patch.object(mailer.smtplib,'SMTP_SSL',SMTP):
        mailer.dispatch(sender=mailer.deliver);mailer.dispatch(sender=mailer.deliver)
    assert len(captured)==1
    with store.engine.connect() as conn:assert conn.execute(select(store.outbox.c.status)).scalar_one()=='unknown'


def test_legacy_unsent_rows_consolidated_without_resending_sent_or_unknown(context,monkeypatch):
    monthly.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    with store.mutation() as conn:
        conn.execute(monthly.deliveries.delete())
        for i,address in enumerate(member_policy.active_members()):
            conn.execute(store.insert(monthly.deliveries).values(id='old-'+str(i),period=PERIOD,recipient=address['email'],
                status='sent' if i==0 else 'unknown' if i==1 else 'pending',attempts=0,next_attempt=0))
    monkeypatch.setenv('MAIL_MODE','smtp');calls=[]
    monthly.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    monthly.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    assert len(calls)==1 and len(calls[0]['payload']['recipients'])==9
    assert 'tiepnv@uit.edu.vn' not in calls[0]['payload']['recipients']
    assert 'thindv@uit.edu.vn' not in calls[0]['payload']['recipients']


def test_journal_and_conference_counts_deduplicate_and_include_isi(context):
    rows=[paper(id='j',ranking='Q1',index='ISI',memberIds=[2]),paper(id='duplicate',ranking='Q1',index='ISI',memberIds=[1]),
          paper(id='c',title='Conference research',memberIds=[2]),paper(id='unknown',title='Unknown kind',ranking='',memberIds=[2]),
          paper(id='paused',title='Huy only',memberIds=[7])]
    stats=summarize(compose(rows,PERIOD))['metrics']['paper']
    assert stats['journal']==1 and stats['conference']==1 and stats['unclassified']==1
    assert stats['works']==3 and stats['isiOnly']==1


def test_future_keywords_do_not_promote_unrelated_heading_or_review_work(context):
    report=compose([],PERIOD)
    report['sections']['b1']='''Công bố khoa học:
Mua 3 máy tính (Đặng Văn Thìn)
Review 4 paper cho hội nghị (Đặng Văn Thìn)
Nộp 02 bài báo tạp chí Q1 (Đặng Văn Thìn)
Đề tài nghiên cứu:
Tổ chức teambuilding (Đặng Văn Thìn)
Đăng ký 01 đề tài NAFOSTED (Đặng Văn Thìn)
01 NCS sẽ báo cáo chuyên đề 3 (Đặng Văn Thìn)
Tiếp tục viết bài báo (Đặng Văn Thìn)'''
    summary=summarize(report);school=form_sections(report)
    assert '02 bài báo tạp chí Q1' in school['b1']
    assert '01 đề tài NCKH cấp NAFOSTED' in school['b1']
    assert '01 NCS sẽ báo cáo chuyên đề 3' in school['b1']
    assert 'máy tính' not in school['b1'] and 'teambuilding' not in school['b1'] and 'Review' not in school['b1']
    assert len([x for x in summary['planReview'] if x['counted']])==3
    discussion=doc_text(docx_bytes(report,'discussion'))
    assert 'teambuilding' in discussion and 'Tiếp tục viết bài báo' in discussion


def login_as(c,username,monkeypatch):
    monkeypatch.setenv('MEMBER_PASSWORD','member-test-password')
    r=c.post('/api/login',headers=HEADERS,json={'username':username,'password':'member-test-password'})
    assert r.status_code==200,r.text
    return r.json()


def test_reminder_drops_reply_all_line_and_is_signed_by_the_sender(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp')
    body=preview(context).json()['body']       # shared admin account
    assert 'Trả lời tất cả' not in body and body.endswith('Cảm ơn mọi người.\nMMLab')
    assert login_as(context,'tiepnv',monkeypatch)['role']=='admin'
    p=preview(context).json()
    assert 'Trả lời tất cả' not in p['body'] and p['body'].endswith('Cảm ơn mọi người.\nN.V.Tiệp')
    assert send(context,p['token']).status_code==202
    with store.engine.connect() as conn:
        queued=conn.execute(select(store.outbox.c.payload)).scalars().all()
    assert len(queued)==1 and queued[0]['body'].endswith('Cảm ơn mọi người.\nN.V.Tiệp')


def test_only_named_accounts_sign_with_their_name():
    assert mails.signature('tiepnv')=='N.V.Tiệp'
    assert mails.signature('admin')==mails.signature(None)==mails.signature('danhnt')=='MMLab'


def test_automatic_monthly_mail_is_signed_by_the_bot(context):
    assert monthly.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    with store.engine.connect() as conn:
        payload=conn.execute(select(monthly.batches.c.payload).where(monthly.batches.c.period==PERIOD)).scalar_one()
    body=payload['body']
    assert body.endswith('Cảm ơn mọi người.\nMMLab Bot')
    assert body==mails.digest_body(PERIOD,'2026-10')
    assert payload['subject']=='[MMLab] Báo cáo công tác tháng 9/2026'
    assert 'Trả lời tất cả' not in body and 'Report Agent' not in body and 'mình' not in body    # a bot does not say "I"
    assert 'báo cáo tháng 9/2026' in body.lower() and 'kế hoạch tháng 10.' in body and '2026-09' not in body
    assert body.index('Nhập công trình') < body.index('Cảm ơn mọi người')                       # the link used to follow the signature


def test_reminder_goes_only_to_the_chosen_members(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp')
    everyone=preview(context).json()['recipients']
    assert len(everyone)==11
    chosen=['thindv@uit.edu.vn','vund@uit.edu.vn']
    p=preview(context,recipients=chosen).json()
    assert p['recipients']==chosen
    assert send(context,p['token']).status_code==202
    with store.engine.connect() as conn:
        rows=conn.execute(select(store.outbox.c.payload)).scalars().all()
    assert len(rows)==1 and rows[0]['recipients']==chosen and rows[0]['kind']=='group-reminder'
    # another selection is another mail, not a duplicate of the first
    second=preview(context,recipients=['danhnt@uit.edu.vn']).json()
    r=send(context,second['token']);assert r.status_code==202 and not r.json()['duplicate']


def test_reminder_rejects_empty_outside_and_paused_recipients(context,monkeypatch):
    assert preview(context,recipients=[]).status_code==422                    # nobody chosen is never "everybody"
    assert preview(context,recipients=['someone@example.test']).status_code==422
    assert preview(context,recipients=['thindv@uit.edu.vn','someone@example.test']).status_code==422
    monkeypatch.setenv('MEMBER_PAUSES_JSON',json.dumps({'7':{'from':'2026-01','until':None}}))
    assert preview(context,recipients=['huycq@uit.edu.vn']).status_code==422  # paused member
    assert preview(context,recipients=['thindv@uit.edu.vn']).status_code==200


def test_admin_can_retype_subject_and_body_and_that_text_is_what_is_queued(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp')
    def custom(**extra):
        return context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={
            'kind':'reminder','revision':draft(context)['revision'],'recipients':['thindv@uit.edu.vn'],**extra})
    p=custom(subject='  Nhắc báo cáo tháng 9  ',body='Chào cả nhà,\r\n\r\nNhớ gửi báo cáo trước thứ sáu.\x00\nN.V.Tiệp').json()
    assert p['subject']=='Nhắc báo cáo tháng 9'
    assert p['body']=='Chào cả nhà,\n\nNhớ gửi báo cáo trước thứ sáu.\nN.V.Tiệp'
    r=send(context,p['token']);assert r.status_code==202
    again=custom(subject='Nhắc báo cáo tháng 9',body='Một nội dung khác').json()
    r2=send(context,again['token']);assert r2.status_code==202 and not r2.json()['duplicate']   # same person, other text
    with store.engine.connect() as conn:
        rows=conn.execute(select(store.outbox.c.payload)).scalars().all()
    assert sorted(x['body'] for x in rows)==['Chào cả nhà,\n\nNhớ gửi báo cáo trước thứ sáu.\nN.V.Tiệp','Một nội dung khác']
    assert all(x['recipients']==['thindv@uit.edu.vn'] and x['kind']=='group-reminder' for x in rows)
    assert send(context,p['token']).json()['duplicate']                                           # resending the first is a duplicate


def test_retyped_text_is_validated_and_cannot_inject_headers(context):
    def custom(**extra):
        return context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={
            'kind':'reminder','revision':draft(context)['revision'],'recipients':['thindv@uit.edu.vn'],**extra})
    assert custom(subject='Hello\r\nBcc: hidden@example.test').status_code==422
    assert custom(subject='   ').status_code==422
    assert custom(subject='x'*201).status_code==422
    assert custom(body='   ').status_code==422
    assert custom(body='ê'*(mails.MAX_BODY+1)).status_code==422
    big=custom(body=''.join(chr(0x1ea0+(i*7919)%90) for i in range(mails.MAX_BODY)))
    assert big.status_code==200 and len(big.json()['token'])<16000                                # the longest text still fits the token
    outside=custom(body='ok').json()
    assert custom(body='ok').status_code==200 and outside['recipients']==['thindv@uit.edu.vn']
    named=context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={'kind':'reminder','revision':draft(context)['revision'],'recipients':['someone@example.test']})
    assert named.status_code==422 and 'someone@example.test' in named.json()['error']


def test_preview_names_the_sender_mailbox(context):
    assert preview(context).json()['from']==store.mailbox()


def test_reminder_reads_like_a_person_wrote_it(context):
    body=preview(context).json()['body']
    assert body==mails.reminder_body(PERIOD,'2026-10')                       # the app shows exactly this text
    assert 'báo cáo tháng 9/2026' in body and 'đã làm trong tháng 9)' in body and 'kế hoạch tháng 10)' in body
    assert '2026-09' not in body and '2026-10' not in body
    assert body.startswith('Chào mọi người,') and 'Kính gửi' not in body and 'Trân trọng' not in body
    assert 'https://reports.example.test/reporter/reports' in body and 'Nhập công trình' in body
    assert mails.reminder_body('2026-12','2027-01').count('12/2026')==1 and '1/2027' in mails.reminder_body('2026-12','2027-01')
    assert len(body.splitlines())<=14                                          # short enough to read in one glance


def test_there_is_no_school_mail(context):
    """The school gets the Google Form only; the mail endpoints take reminders and nothing else."""
    assert context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={
        'kind':'school','revision':draft(context)['revision'],'recipients':['office@example.test']}).status_code==422
    assert not hasattr(mails,'school_body') and 'school-report' not in mails.GROUP_KINDS
    p=preview(context).json()
    assert set(p)=={'token','from','recipients','subject','body','edited'}         # no attachment, no school sections


GUIDE='Hướng dẫn chi tiết gửi báo cáo tháng tại link sau: https://docs.google.com/document/d/abc123/edit?tab=t.0'


def with_guide(body):
    item2=next(line for line in body.splitlines() if line.startswith('2. '))
    return body.replace(item2+'\n\n',item2+'\n\n'+GUIDE+'\n\n')


def mail_preview(c,period=PERIOD,**extra):
    r=c.post(f'/api/monthly/{period}/mail-preview',headers=HEADERS,json={'kind':'reminder',**extra})
    assert r.status_code==200,r.text
    return r.json()


def test_edited_text_is_kept_and_follows_the_next_months(context):
    first=mail_preview(context)
    assert not first['edited']
    edited=mail_preview(context,body=with_guide(first['body']))
    assert edited['edited'] and GUIDE in edited['body']
    again=mail_preview(context)                                           # reopening the dialog does not bring the old text back
    assert again['body']==edited['body'] and again['edited']
    october=mail_preview(context,'2026-10')
    assert GUIDE in october['body'] and october['subject']=='[MMLab] Báo cáo công tác tháng 10/2026'
    assert october['body']==with_guide(mails.reminder_body('2026-10','2026-11','mmlab'))
    subject=mail_preview(context,subject='Nhắc báo cáo tháng 9/2026')        # the subject alone; the kept body stays
    assert subject['subject']=='Nhắc báo cáo tháng 9/2026' and GUIDE in subject['body']
    assert mail_preview(context,'2026-12')['subject']=='Nhắc báo cáo tháng 12/2026'
    reset=mail_preview(context,reset=True)
    assert not reset['edited'] and reset['body']==first['body'] and reset['subject']==first['subject']
    assert mail_preview(context,'2026-10')['body']==mails.reminder_body('2026-10','2026-11','mmlab')


def test_months_move_but_days_and_links_stay():
    text='Báo cáo tháng 12/2026 trước ngày 28/12. Đã (tháng 12), Sẽ (kế hoạch tháng 1/2027). Tháng 12 bận. https://x.test/12/2026a'
    moved=mails.move_months(text,'2026-12','2027-01')
    assert moved=='Báo cáo tháng 1/2027 trước ngày 28/12. Đã (tháng 1), Sẽ (kế hoạch tháng 2). Tháng 1 bận. https://x.test/12/2026a'
    assert mails.move_months('tháng 10/2026, tháng 10 và tháng 11','2026-10','2026-11')=='tháng 11/2026, tháng 11 và tháng 12'
    assert mails.move_months('tháng 11/2026, tháng 11 và tháng 12','2026-11','2026-12')=='tháng 12/2026, tháng 12 và tháng 1/2027'
    assert mails.move_months(text,'2026-12','2026-12')==text


def test_a_link_to_the_app_follows_the_site_when_it_moves(monkeypatch):
    """The wording an admin typed is kept word for word, but a link to the app itself must not stay on the old address."""
    monkeypatch.setenv('PUBLIC_BASE_URL','https://mmlab.uit.edu.vn/reporter')
    monkeypatch.setenv('APP_ORIGIN','https://mmlab.uit.edu.vn,https://flycody.cloud')
    text=('Hướng dẫn: https://docs.google.com/document/d/abc123/edit?tab=t.0\n'
          'Không có email thì vào https://flycody.cloud/reporter/reports, chọn "Nhập công trình".')
    moved=mails.move_host(text)
    assert 'vào https://mmlab.uit.edu.vn/reporter/reports, chọn' in moved   # the comma after it is not swallowed
    assert 'https://docs.google.com/document/d/abc123/edit?tab=t.0' in moved  # somebody else's link is left alone
    assert 'flycody' not in moved
    assert mails.move_host('https://flycody.cloud')=='https://mmlab.uit.edu.vn/reporter'
    assert mails.move_host(moved)==moved                                   # already on the new address
    monkeypatch.setenv('APP_ORIGIN','https://mmlab.uit.edu.vn')
    assert mails.move_host(text)==text                                     # no other address belongs to this app


def test_kept_wording_from_the_old_address_is_sent_with_the_new_one(context,monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL','https://mmlab.uit.edu.vn/reporter')
    monkeypatch.setenv('APP_ORIGIN','http://testserver,https://flycody.cloud')
    mail_preview(context,body='Chào mọi người,\n\nKhông có email thì vào https://flycody.cloud/reporter/reports nhé.')
    body=mail_preview(context)['body']
    assert 'https://mmlab.uit.edu.vn/reporter/reports' in body and 'flycody' not in body


def test_kept_text_is_validated_like_a_sent_one(context):
    for bad in ({'subject':'Hello\r\nBcc: hidden@example.test'},{'subject':' '},{'body':' '}):
        assert context.post(f'/api/monthly/{PERIOD}/mail-preview',headers=HEADERS,json={'kind':'reminder',**bad}).status_code==422
    with store.engine.connect() as conn:
        value=conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key==mails.text_key())).scalar_one_or_none()
    assert value is None or 'hidden@' not in value


def queued():
    with store.engine.connect() as conn:return conn.execute(select(store.outbox)).mappings().all()


def test_automatic_reminder_on_the_friday_before_the_last_monday_once(context,monkeypatch):
    monkeypatch.setenv('MAIL_MODE','smtp')
    mail_preview(context,body=with_guide(mail_preview(context)['body']))           # the admin's wording, kept
    assert not monthly.enqueue_reminder(datetime(2026,9,25,8,59,tzinfo=VN))       # last Monday is 28/9, Friday 25/9
    assert not queued()
    assert monthly.enqueue_reminder(datetime(2026,9,25,9,tzinfo=VN))
    assert not monthly.enqueue_reminder(datetime(2026,9,26,9,tzinfo=VN))
    rows=queued();assert len(rows)==1
    payload=rows[0]['payload']
    assert payload['kind']=='group-reminder' and payload['period']==PERIOD and len(payload['recipients'])==11
    assert payload['subject']=='[MMLab] Báo cáo công tác tháng 9/2026' and GUIDE in payload['body']
    calls=[];mailer.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    first=calls[0]['payload'];assert 'in_reply_to' not in first
    monthly.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    monthly.dispatch(sender=lambda row:calls.append(row) or ('sent',None))
    assert calls[1]['payload']['in_reply_to']==first['message_id']                # the digest answers in the reminder's thread
    assert calls[1]['payload']['subject']=='Re: '+first['subject']


def test_automatic_reminder_window_mode_and_earlier_manual_mail(context,monkeypatch):
    assert not monthly.enqueue_reminder(datetime(2026,9,25,10,tzinfo=VN))           # preview mode: nothing is held for later
    monkeypatch.setenv('MAIL_MODE','smtp')
    assert not monthly.enqueue_reminder(datetime(2026,9,28,9,tzinfo=VN))            # the digest's time: too late
    assert not monthly.enqueue_reminder(datetime(2026,9,10,9,tzinfo=VN))
    assert send(context,preview(context).json()['token']).status_code==202          # the admin reminded the members already
    assert not monthly.enqueue_reminder(datetime(2026,9,26,9,tzinfo=VN))            # a stopped worker catching up does not resend
    assert len(queued())==1
    monkeypatch.setenv('MONTHLY_REPORTS_ENABLED','false')
    assert not monthly.enqueue_reminder(datetime(2026,10,23,9,tzinfo=VN))
    monkeypatch.setenv('MONTHLY_REPORTS_ENABLED','true')
    assert monthly.enqueue_reminder(datetime(2026,10,23,9,tzinfo=VN))              # another month is another reminder
    assert monthly.next_reminder(datetime(2026,10,23,9,tzinfo=VN))=='2026-11-27T09:00:00+07:00'
    assert monthly.next_reminder(datetime(2026,10,1,tzinfo=VN))=='2026-10-23T09:00:00+07:00'
    assert monthly.next_reminder(datetime(2026,12,26,tzinfo=VN))=='2027-01-22T09:00:00+07:00'


def test_last_day_of_the_month_reminds_the_director_to_fill_the_school_form_with_a_copy(context,monkeypatch):
    from school_form_link import history
    with store.mutation() as conn:conn.execute(history.delete())
    assert not monthly.enqueue_school_reminder(datetime(2026,11,30,9,tzinfo=VN))      # preview mode: nothing is held
    monkeypatch.setenv('MAIL_MODE','smtp');monkeypatch.setenv('MMLAB_APP_PASSWORD','test-only')
    assert not monthly.enqueue_school_reminder(datetime(2026,11,29,9,tzinfo=VN))
    assert not monthly.enqueue_school_reminder(datetime(2026,11,30,8,59,tzinfo=VN))
    assert monthly.enqueue_school_reminder(datetime(2026,11,30,9,tzinfo=VN))          # November ends on the 30th
    assert not monthly.enqueue_school_reminder(datetime(2026,11,30,15,tzinfo=VN))     # once
    assert monthly.school_reminder_date(2026,12).day==31 and monthly.school_reminder_date(2027,2).day==28
    [row]=queued()
    assert row['payload']['subject']=='[MMLab] Nhắc nộp báo cáo tháng 11/2026 cho trường'
    captured=[]
    class SMTP:
        def __init__(self,*a,**kw):pass
        def login(self,*a):pass
        def send_message(self,message,from_addr,to_addrs):captured.append((message,to_addrs));return {}
        def quit(self):pass
    with patch.object(mailer.smtplib,'SMTP_SSL',SMTP):mailer.dispatch()
    [(message,to)]=captured
    assert to==['tiepnv@uit.edu.vn','23560056@gm.uit.edu.vn']
    assert str(message['To'])=='tiepnv@uit.edu.vn' and str(message['Cc'])=='23560056@gm.uit.edu.vn'
    body=message.get_body().get_content()
    assert body.startswith('Em chào thầy,') and 'https://reports.example.test/reporter/monthly' in body and 'Điền form báo cáo' in body
    assert '#submit=' not in body and body.rstrip().endswith('Em cảm ơn thầy.\nThân ái và quyết thắng\nMMLab Bot')
    assert queued()[0]['status']=='sent'
    # Once the form was opened for the month, there is nothing to remind.
    with store.mutation() as conn:
        conn.execute(store.insert(history).values(period='2026-12',opened_by='tiepnv',opened_at='2026-12-28T10:00:00+07:00',
                                                  content_hash='x',omitted=[],fields=[],form_url='https://docs.google.com/forms/d/e/x/viewform'))
    assert not monthly.enqueue_school_reminder(datetime(2026,12,31,9,tzinfo=VN))
