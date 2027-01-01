"""Live monthly drafts and last-Monday digests with durable delivery records."""
import base64
import calendar
import hashlib
import json
import os
import time
from copy import deepcopy
from difflib import SequenceMatcher
from typing import Literal
from datetime import datetime, timedelta
from sqlalchemy import Table, Column, String, JSON, Integer, Float, select, update
from pydantic import BaseModel, ConfigDict, Field
from fastapi import HTTPException
import app_config
import store
import mailer
import member_policy
import report_mailing
from monthly_report import VN, SECTIONS, compose, docx_bytes, validate_period, DEFAULT_STRATEGY
from mmlab_pipeline.members import DIRECTORY
from monthly_layout import paired_report, LAYOUT
from school_report import with_statistics, school_projection
from discussion_report import by_member
from school_statistics import prior_papers
from school_form import form_sections, school_drift

drafts=Table('monthly_drafts',store.meta,Column('period',String,primary_key=True),Column('payload',JSON,nullable=False),Column('revision',Integer,nullable=False))
batches=Table('monthly_batches',store.meta,Column('period',String,primary_key=True),Column('payload',JSON,nullable=False),Column('created_at',String,nullable=False))
deliveries=Table('monthly_deliveries',store.meta,Column('id',String,primary_key=True),Column('period',String,nullable=False),Column('recipient',String,nullable=False),
                 Column('status',String,nullable=False),Column('attempts',Integer,nullable=False),Column('next_attempt',Float,nullable=False),Column('last_error',String),Column('sent_at',String))


class DraftEdit(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid')
    revision:int=Field(ge=0)
    strategyLabel:str=Field(min_length=1,max_length=300)
    signatory:str=Field(min_length=1,max_length=200)
    sections:dict[str,str]
    scopusTarget:int|None=Field(default=None,ge=1,le=100000)
    paperScope:Literal['month','year']='month'


def due_date(year,month):
    """The last <MONTHLY_SEND_WEEKDAY> of the month, at <MONTHLY_SEND_HOUR>; both are set on the settings page."""
    last=calendar.monthrange(year,month)[1]
    day=last-((datetime(year,month,last).weekday()-app_config.send_weekday())%7)
    return datetime(year,month,day,app_config.send_hour(),0,tzinfo=VN)


def latest_due(now):
    now=now.astimezone(VN)
    due=due_date(now.year,now.month)
    if now<due:
        due=due_date(now.year-1 if now.month==1 else now.year,12 if now.month==1 else now.month-1)
    return due


def next_due(now=None):
    now=(now or datetime.now(VN)).astimezone(VN)
    due=due_date(now.year,now.month)
    if now>=due:due=due_date(now.year+int(now.month==12),1 if now.month==12 else now.month+1)
    return due.isoformat()


def reminder_date(year,month):
    """A few days before the digest, at its hour: members are reminded then and reply in the same thread."""
    return due_date(year,month)-timedelta(days=app_config.reminder_days_before())


def next_reminder(now=None):
    now=(now or datetime.now(VN)).astimezone(VN)
    at=reminder_date(now.year,now.month)
    if now>=at:at=reminder_date(now.year+int(now.month==12),1 if now.month==12 else now.month+1)
    return at.isoformat()


def _changes(base, changed):
    return [(i, j, changed[a:b]) for tag, i, j, a, b
            in SequenceMatcher(None, base, changed, autojunk=False).get_opcodes()
            if tag != 'equal']


def _overlap(a, b):
    i, j, _ = a
    k, l, _ = b
    if i == j and k == l:
        return False  # Independent additions at the same boundary are both kept.
    if i == j:
        return k < i < l
    if k == l:
        return i < k < j
    return max(i, k) < min(j, l)


def _merge_body(base, edited, latest):
    if edited == base:
        return latest, False
    if latest == base or edited == latest:
        return edited, False
    original = base.splitlines()
    manual = _changes(original, edited.splitlines())
    incoming = _changes(original, latest.splitlines())
    accepted, conflict = [], False
    for change in incoming:
        overlapping = [other for other in manual if _overlap(change, other)]
        if overlapping:
            conflict |= change not in overlapping
            continue  # Preserve a user's edit over a conflicting source change.
        i, j, lines = change
        if i == j:
            own_insertions = {line for a, b, text in manual if a == b == i for line in text}
            lines = [line for line in lines if line not in own_insertions]
        accepted.append((i, j, lines))
    output, position = [], 0
    for i, j, lines in sorted(accepted + manual, key=lambda x: (x[0], x[1])):
        output.extend(original[position:i])
        output.extend(lines)
        position = max(position, j)
    output.extend(original[position:])
    return '\n'.join(output), conflict


def _persist(conn, report):
    stmt = store.insert(drafts).values(period=report['period'], payload=report, revision=report['revision'])
    conn.execute(stmt.on_conflict_do_update(index_elements=['period'], set_={
        'payload': stmt.excluded.payload, 'revision': stmt.excluded.revision}))


def read_draft(period, conn=None, fresh=False):
    validate_period(period)
    if conn is None:
        with store.mutation() as c:
            return read_draft(period, c, fresh)
    saved = conn.execute(select(drafts).where(drafts.c.period == period)).mappings().first()
    records = conn.execute(select(store.reports.c.payload).where(
        store.reports.c.mailbox == store.mailbox()).order_by(store.reports.c.id)).scalars().all()
    generated = compose(records, period)
    fingerprint = hashlib.sha256(json.dumps(
        {k: generated.get(k) for k in ('sections', 'counts', 'records', 'works', 'paperHistory', 'reviewNotes', 'assemblyVersion')},
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    previous = paired_report(saved['payload']) if saved else None
    report = deepcopy(generated)
    defaults = conn.execute(select(store.workflow_settings.c.value).where(
        store.workflow_settings.c.key == f'school_kpi:{store.mailbox()}:{period[:4]}')).scalar_one_or_none()
    if defaults:
        report.update(json.loads(defaults))
    if previous:
        for key in ('strategyLabel', 'signatory', 'scopusTarget', 'paperScope', 'schoolEdit'):
            if key in previous:
                report[key] = previous[key]
        report['sections']['recommendations'] = previous['sections'].get('recommendations', '')
        if 'legacyDraft' in previous:
            report['legacyDraft'] = previous['legacyDraft']
    if report['strategyLabel'] == 'KHCL Trường giai đoạn 2021-2025':
        report['strategyLabel'] = DEFAULT_STRATEGY
    report['syncNotes'] = list(previous.get('syncNotes', [])) if previous else []
    if previous and '_sourceBase' in previous:
        for key in ('a1', 'b1'):
            report['sections'][key], conflict = _merge_body(
                previous['_sourceBase'].get(key, ''),
                previous['sections'].get(key, ''), generated['sections'].get(key, ''))
            if conflict:
                note = f"Phần {key[0].upper()}: giữ nội dung bạn đã sửa ở dòng có thay đổi từ nguồn; cần đối chiếu."
                if note not in report['syncNotes']:
                    report['syncNotes'].append(note)
    elif previous:
        # Old releases stored no baseline: preserve the complete old draft for
        # review instead of guessing which stale lines were intentional edits.
        report['legacyDraft'] = deepcopy(saved['payload'])
    report['_sourceBase'] = {key: generated['sections'].get(key, '') for key in ('a1', 'b1')}
    report['_sourceFingerprint'] = fingerprint
    report['autoSync'] = True
    report['customized'] = any(report['sections'][key] != report['_sourceBase'][key] for key in ('a1', 'b1'))
    changed = not previous or previous.get('_sourceFingerprint') != fingerprint or '_sourceBase' not in previous
    report['revision'] = saved['revision'] + int(changed) if saved else 0
    report['generatedAt'] = generated['generatedAt'] if changed else previous.get('generatedAt', generated['generatedAt'])
    report = with_statistics(report)
    if changed:
        _persist(conn, report)
    if fresh:
        # Explicit reset is a preview until the user saves it.
        report['sections'].update(report['_sourceBase'])
        report['customized'] = False
        report['syncNotes'] = []
        report = with_statistics(report)
    return report


def dismiss_legacy(period):
    """Forget the pre-auto-sync copy kept for comparison; the live draft and every edit stay as they are."""
    validate_period(period)
    with store.mutation() as conn:
        report = read_draft(period, conn)
        if 'legacyDraft' not in report:
            return report
        report.pop('legacyDraft')
        report['revision'] += 1
        _persist(conn, report)
    return report


def preview(period):
    """The two Word variants projected from the current merged draft."""
    report = read_draft(period)
    school = form_sections(report)
    return {
        'period': report['period'], 'planPeriod': report['planPeriod'],
        'strategyLabel': report['strategyLabel'], 'signatory': report['signatory'],
        'revision': report['revision'], 'paperScope': report.get('paperScope', 'month'),
        'discussion': by_member(report),
        'school': school,
        'recommendations': report['sections'].get('recommendations', '').strip(),
        'schoolEdit': {phase: {'drift': drift} for phase, drift in school_drift(report).items()},
    }


def save_draft(period,data):
    validate_period(period)
    if set(data.sections) not in ({'a1','b1'},set(SECTIONS)) or any(len(v)>100000 for v in data.sections.values()):
        raise HTTPException(422,'Nội dung các phần chưa đúng hoặc quá dài.')
    with store.mutation() as conn:
        before=conn.execute(select(drafts).where(drafts.c.period==period)).mappings().first()
        report=read_draft(period,conn)
        if data.revision!=report['revision'] and (not before or before['revision']!=data.revision):
            raise HTTPException(409,'Báo cáo tháng đã được cập nhật ở phiên khác. Nội dung bạn đang sửa vẫn giữ trên màn hình; sao chép trước khi tải lại.')
        sections={**report['sections'],'a1':data.sections['a1'],'b1':data.sections['b1']}
        notes=[]
        if data.revision!=report['revision']:
            # Source arrived while this user was typing. Merge it under the same
            # lock; edits by another user still fail the revision check above.
            original=paired_report(before['payload'])
            for key in ('a1','b1'):
                sections[key],conflict=_merge_body(original['sections'].get(key,''),data.sections[key],report['sections'].get(key,''))
                if conflict:notes.append(f"Phần {key[0].upper()}: giữ nội dung bạn đã sửa ở dòng có thay đổi từ nguồn; cần đối chiếu.")
        customized=any(sections[key]!=report['_sourceBase'][key] for key in ('a1','b1'))
        report.update(strategyLabel=data.strategyLabel,signatory=data.signatory,sections=sections,layoutVersion=LAYOUT,revision=report['revision']+1,customized=customized,syncNotes=notes)
        for key in ('scopusTarget','paperScope'):
            if key in data.model_fields_set:report[key]=getattr(data,key)
        report=with_statistics(report)
        if report['paperScope']=='year' and {'paperScope','scopusTarget'} & data.model_fields_set:
            defaults=json.dumps({'paperScope':'year','scopusTarget':report['scopusTarget']})
            pref=store.insert(store.workflow_settings).values(key=f'school_kpi:{store.mailbox()}:{period[:4]}',value=defaults)
            conn.execute(pref.on_conflict_do_update(index_elements=['key'],set_={'value':pref.excluded.value}))
        stmt=store.insert(drafts).values(period=period,payload=report,revision=report['revision'])
        conn.execute(stmt.on_conflict_do_update(index_elements=['period'],set_={'payload':stmt.excluded.payload,'revision':stmt.excluded.revision}))
    return report


def enqueue_due(now=None):
    now=(now or datetime.now(VN)).astimezone(VN)
    if os.getenv('MONTHLY_REPORTS_ENABLED','true').lower()!='true':return False
    due=latest_due(now);period=due.strftime('%Y-%m')
    with store.mutation() as conn:
        activation=conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key=='monthly_started')).scalar_one()
        if due<datetime.fromisoformat(activation):return False
        if conn.execute(select(batches.c.period).where(batches.c.period==period)).first():return False
        report=read_draft(period,conn)
        report['generatedAt']=now.isoformat()
        attachments=[{'name':f'mmlab-{report["planPeriod"]}-{variant}.docx','content':base64.b64encode(docx_bytes(report,variant)).decode(),
                      'subtype':'vnd.openxmlformats-officedocument.wordprocessingml.document'} for variant in ('discussion','school')]
        payload={'subject':report_mailing.subject(period), 'kind':'monthly-group', 'shared':True,
                 'recipients':report_mailing.recipients(), 'thread_key':report_mailing.thread_key(period),
                 'body':report_mailing.digest_body(period,report['planPeriod']),
                 'attachments':attachments}
        conn.execute(store.insert(batches).values(period=period,payload=payload,created_at=now.isoformat()))
        if payload['recipients']:
            conn.execute(store.insert(deliveries).values(id=group_id(period),period=period,
                recipient=', '.join(payload['recipients']),status='pending',attempts=0,next_attempt=0))
    return True


def enqueue_reminder(now=None):
    """Between the Friday reminder time and the digest, catching up after a stopped worker; never after the digest."""
    now=(now or datetime.now(VN)).astimezone(VN)
    if os.getenv('MONTHLY_REPORTS_ENABLED','true').lower()!='true':return False
    # In preview mode nothing is queued: a held reminder would go out late, once mail is turned on.
    if mailer.mode()!='smtp':return False
    due=due_date(now.year,now.month)
    if not reminder_date(now.year,now.month)<=now<due:return False
    return report_mailing.enqueue_automatic(due.strftime('%Y-%m'))


def school_reminder_date(year,month):
    """The last day of the month (30, 31, or 28/29 in February), at <SCHOOL_REMINDER_HOUR>."""
    return datetime(year,month,calendar.monthrange(year,month)[1],app_config.school_reminder_hour(),tzinfo=VN)


def enqueue_school_reminder(now=None):
    """From 09:00 on the last day until the month ends, catching up after a stopped worker; never in a later month."""
    now=(now or datetime.now(VN)).astimezone(VN)
    if os.getenv('MONTHLY_REPORTS_ENABLED','true').lower()!='true':return False
    if mailer.mode()!='smtp':return False
    if now<school_reminder_date(now.year,now.month):return False
    return report_mailing.enqueue_school_reminder(now.strftime('%Y-%m'))


def group_id(period):
    return hashlib.sha256(f'monthly-group:{store.mailbox()}:{period}'.encode()).hexdigest()


def consolidate_pending(conn):
    """Upgrade old unsent recipient rows into one envelope; never resend old mail."""
    periods=conn.execute(select(deliveries.c.period).where(deliveries.c.status.in_(['pending','retry'])).distinct()).scalars().all()
    for period in periods:
        ident=group_id(period)
        old=conn.execute(select(deliveries).where(deliveries.c.period==period, deliveries.c.id!=ident,
            deliveries.c.status.in_(['pending','retry']))).mappings().all()
        if not old:continue
        # A failed/uncertain old send is not included in the consolidated queue.
        to=sorted({r['recipient'] for r in old if member_policy.mail_allowed(r['recipient'])})
        exists=conn.execute(select(deliveries.c.id).where(deliveries.c.id==ident)).first()
        if to and not exists:
            conn.execute(store.insert(deliveries).values(id=ident,period=period,recipient=', '.join(to),
                status='pending',attempts=0,next_attempt=0))
        conn.execute(update(deliveries).where(deliveries.c.id.in_([r['id'] for r in old])).values(
            status='cancelled',last_error='Đã gộp vào một email chung cho các người nhận còn lại.'))


def dispatch(sender=mailer.deliver):
    if mailer.mode()!='smtp':return
    with store.mutation() as conn:
        consolidate_pending(conn)
        ids=conn.execute(select(deliveries.c.id).where(deliveries.c.status.in_(['pending','retry']),deliveries.c.next_attempt<=time.time()).limit(12)).scalars().all()
    for ident in ids:
        with store.mutation() as conn:
            row=conn.execute(select(deliveries).where(deliveries.c.id==ident)).mappings().one()
            if row['status'] not in ('pending','retry'):continue
            payload=dict(conn.execute(select(batches.c.payload).where(batches.c.period==row['period'])).scalar_one())
            row=dict(row)
            payload.update(kind='monthly-group',shared=True,recipients=[a.strip() for a in row['recipient'].split(',')],
                           subject=report_mailing.subject(row['period']),thread_key=report_mailing.thread_key(row['period']))
            # A batch put together before the site moved still holds links to the old address.
            payload['body']=report_mailing.move_host(payload.get('body') or '')
            payload=report_mailing.prepare(conn,{**row,'payload':payload})
            if not payload['recipients']:
                conn.execute(update(deliveries).where(deliveries.c.id==ident).values(status='cancelled',last_error='Không có người nhận đang tham gia.'))
                continue
            row['recipient']=', '.join(payload['recipients'])
            conn.execute(update(deliveries).where(deliveries.c.id==ident).values(status='sending',attempts=row['attempts']+1,recipient=row['recipient']))
        state,error=sender({**row,'payload':payload})
        if state=='retry' and row['attempts']>=4:state='failed'
        with store.mutation() as conn:
            if state=='sent':report_mailing.record_sent(conn,payload)
            conn.execute(update(deliveries).where(deliveries.c.id==ident,deliveries.c.status=='sending').values(
                status=state,last_error=error,sent_at=store.now() if state=='sent' else None,next_attempt=time.time()+min(3600,60*2**row['attempts'])))


def recover_interrupted():
    with store.mutation() as conn:
        conn.execute(update(deliveries).where(deliveries.c.status=='sending').values(status='unknown',last_error='Cần kiểm tra thư đã gửi trước khi gửi lại.'))


def schedule_info():
    with store.engine.connect() as conn:
        rows=conn.execute(select(deliveries.c.period,deliveries.c.status)).all()
    return {'enabled':os.getenv('MONTHLY_REPORTS_ENABLED','true').lower()=='true','nextRun':next_due(),'nextReminder':next_reminder(),
            'recipients':[{'name':m['name'],'email':m['email']} for m in member_policy.active_members()],
            'sent':sum(s=='sent' for _,s in rows),'needsAttention':sum(s in ('unknown','failed') for _,s in rows)}
