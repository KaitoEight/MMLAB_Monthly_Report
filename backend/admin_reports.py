"""Admin report editing and soft deletion (a member may also delete what they sent, until an admin has checked it);
source email metadata stays immutable."""
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select, update
from models import Member, MonthlyTasks
from mmlab_pipeline.members import resolve_members, member_matches, sender_matches
from mmlab_pipeline.validator import WorkReport, LABELS
from report_cleanup import assume_status
from settings import mailbox
import store
import intake
import monthly_receipts
import paper_extra


class PaperExtras(BaseModel):
    """What the school's paper form asks for beyond the mail: every field optional, the school's own formats checked."""
    doi: str = Field(default='', max_length=paper_extra.FIELDS['doi'])
    refUrl: str = Field(default='', max_length=paper_extra.FIELDS['refUrl'])
    publishedOn: str = Field(default='', max_length=paper_extra.FIELDS['publishedOn'])
    volume: str = Field(default='', max_length=paper_extra.FIELDS['volume'])
    pdfUrl: str = Field(default='', max_length=paper_extra.FIELDS['pdfUrl'])
    titleVi: str = Field(default='', max_length=paper_extra.FIELDS['titleVi'])
    uitFunded: bool = False
    note: str = Field(default='', max_length=paper_extra.FIELDS['note'])

    @field_validator('doi')
    @classmethod
    def _doi(cls, value):
        return paper_extra.clean_doi(value)

    @field_validator('publishedOn')
    @classmethod
    def _published(cls, value):
        if value and not paper_extra.ISO_DATE.fullmatch(value):
            raise ValueError('Ngày xuất bản phải có dạng YYYY-MM-DD.')
        return value

    @field_validator('pdfUrl', 'refUrl')
    @classmethod
    def _link(cls, value):
        if value and not paper_extra.HTTP_LINK.fullmatch(value):
            raise ValueError('Link phải bắt đầu bằng http:// hoặc https://.')
        return value


EXTRA_FIELDS = tuple(PaperExtras.model_fields)
FOUND = (('doi', 'doiSource'), ('refUrl', 'refSource'))   # what the daily lookup may fill, and its mark


class EditReport(PaperExtras):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    revision: int = Field(ge=0)
    taskGroup: Literal['strategic','routine','unassigned'] = 'unassigned'
    type: Literal['Paper', 'Đề tài', 'NCS', 'Seminar', 'Giải thưởng', 'Báo cáo tháng']
    title: str = Field(min_length=1, max_length=10000)
    status: str = Field(default='', max_length=300)
    authors: str = Field(default='', max_length=30000)
    venue: str = Field(default='', max_length=3000)
    role: str = Field(default='', max_length=300)
    ranking: str = Field(default='', max_length=300)
    index: str = Field(default='', max_length=1000)
    memberId: Member | None = None
    memberIds: list[Member] = Field(default_factory=list, max_length=100)
    monthlyTasks: MonthlyTasks | None = None


class DeleteReport(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    revision: int = Field(ge=0)


class MemberEdit(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', str_strip_whitespace=True)
    revision: int = Field(ge=0)
    title: str | None = Field(default=None, min_length=1, max_length=10000)
    status: str | None = Field(default=None, max_length=300)
    venue: str | None = Field(default=None, max_length=3000)
    role: str | None = Field(default=None, max_length=300)
    ranking: str | None = Field(default=None, max_length=300)
    index: str | None = Field(default=None, max_length=1000)
    monthlyTasks: MonthlyTasks | None = None
    doi: str | None = Field(default=None, max_length=paper_extra.FIELDS['doi'])
    refUrl: str | None = Field(default=None, max_length=paper_extra.FIELDS['refUrl'])
    publishedOn: str | None = Field(default=None, max_length=paper_extra.FIELDS['publishedOn'])
    volume: str | None = Field(default=None, max_length=paper_extra.FIELDS['volume'])
    pdfUrl: str | None = Field(default=None, max_length=paper_extra.FIELDS['pdfUrl'])
    titleVi: str | None = Field(default=None, max_length=paper_extra.FIELDS['titleVi'])
    uitFunded: bool | None = None
    note: str | None = Field(default=None, max_length=paper_extra.FIELDS['note'])


class ConfirmReport(DeleteReport):
    confirmed: Literal[True]


def confirm(ident, data, admin):
    with store.mutation() as conn:
        report=current(conn,ident,data.revision)
        if report['type']!='Paper':raise HTTPException(409,'Chỉ xác nhận thông tin Paper tại đây.')
        if report.get('confirmationStatus')=='confirmed':
            return {'report':report,'alreadyConfirmed':True}
        fields={k:('' if LABELS[k] in report.get('missingFields',[]) else report.get(k) or '') for k in intake.FIELDS}
        model,errors=intake.validation(fields)
        if errors:
            raise HTTPException(422,'Cần sửa trước khi xác nhận: '+'; '.join(LABELS.get(e['field'],e['field'])+': '+e['reason'] for e in errors))
        ids=[m['id'] for m in resolve_members(model.authors)]
        if not ids:raise HTTPException(422,'Cần có ít nhất một thành viên lab trong danh sách tác giả trước khi admin xác nhận.')
        # Do not silently accept an ambiguous duplicate field from the source email.
        if report.get('invalidFields'):
            raise HTTPException(422,'Báo cáo còn lỗi trích xuất. Mở Sửa, kiểm tra và lưu thông tin trước khi xác nhận.')
        report.update({k:getattr(model,k) for k in intake.FIELDS})
        if report.get('memberId') not in ids:report['memberId']=None
        stamp=store.now()
        report.update(memberIds=ids,isValid=True,missingFields=[],invalidFields=[],
                      issues=[] if report.get('memberId') else ['Chưa xác định người phụ trách trong tác giả.'],
                      mappingEvidence=member_matches(model.authors,'Admin confirmed All authors'),
                      confirmationStatus='confirmed',confirmationSource='admin',confirmedBy=admin,confirmedAt=stamp,
                      reportVersion=data.revision+1,
                      warnings=['Thông tin được admin xác nhận; Index/Ranking chưa được xác minh bên ngoài.'])
        rows=conn.execute(select(store.intakes).where(store.intakes.c.report_id==ident,store.intakes.c.status!='cancelled')).mappings().all()
        for row in rows:
            conn.execute(update(store.intakes).where(store.intakes.c.id==row['id']).values(
                fields={k:report[k] for k in intake.FIELDS},original=report,status='confirmed',
                revision=row['revision']+1,confirmed_at=stamp))
            outgoing=conn.execute(select(store.outbox).where(store.outbox.c.id==row['id'])).mappings().first()
            if outgoing and outgoing['status'] in ('pending','retry'):
                payload=dict(outgoing['payload'])
                payload.update(intake.mail_content({**row,'fields':{k:report[k] for k in intake.FIELDS},'original':report},payload['link']))
                conn.execute(update(store.outbox).where(store.outbox.c.id==row['id']).values(payload=payload))
        conn.execute(update(store.reports).where(store.reports.c.id==ident).values(payload=report))
    return {'report':report,'alreadyConfirmed':False}


def current(conn, ident, revision):
    row = conn.execute(select(store.reports.c.payload).where(
        store.reports.c.id == ident, store.reports.c.mailbox == mailbox())).scalar_one_or_none()
    if not row or row.get('deletedAt'):
        raise HTTPException(404, 'Báo cáo không còn tồn tại.')
    if row.get('reportVersion', 0) != revision:
        raise HTTPException(409, 'Báo cáo vừa được thay đổi. Đóng form và mở lại dữ liệu mới trước khi lưu/xóa.')
    return dict(row)


def cancel_intakes(conn, ident):
    ids = select(store.intakes.c.id).where(store.intakes.c.report_id == ident)
    conn.execute(update(store.outbox).where(store.outbox.c.id.in_(ids),
        store.outbox.c.status != 'sent').values(status='cancelled', last_error='Admin đã xóa hoặc đổi loại báo cáo.'))
    conn.execute(update(store.intakes).where(store.intakes.c.report_id == ident).values(status='cancelled', expires=0))


def edit(ident, data, admin, member_id=None):
    with store.mutation() as conn:
        report = current(conn, ident, data.revision)
        if member_id is not None:
            owner = report.get('memberId')
            allowed_owner = (owner == member_id or
                             (report['type'] == 'Báo cáo tháng' and owner is None and report.get('memberIds') == [member_id]) or
                             (report['type'] != 'Báo cáo tháng' and member_id in report.get('memberIds', [])))
            if not allowed_owner:
                raise HTTPException(403, 'Bạn chỉ có thể sửa báo cáo của mình.')
            allowed = {'title', 'monthlyTasks'} if report['type'] == 'Báo cáo tháng' else (
                {'title', 'status', 'venue', 'role', 'ranking', 'index'} if report['type'] in ('Paper', 'Đề tài') else {'title'})
            if report['type'] == 'Paper':
                allowed |= set(EXTRA_FIELDS)
            changes = data.model_dump(exclude_unset=True, exclude={'revision'})
            if not changes or set(changes) - allowed:
                raise HTTPException(422, 'Trường chỉnh sửa không thuộc quyền của thành viên.')
            try:
                data = EditReport.model_validate({
                    'revision': data.revision,
                    'type': report['type'], 'taskGroup': report.get('taskGroup', 'unassigned'),
                    **{k: report.get(k) or '' for k in ('title', 'status', 'authors', 'venue', 'role', 'ranking', 'index')},
                    **paper_extra.current(report),
                    'memberId': owner, 'memberIds': report.get('memberIds', []),
                    'monthlyTasks': report.get('monthlyTasks'), **changes,
                })
            except ValidationError as exc:
                raise HTTPException(422, '; '.join(e['msg'].removeprefix('Value error, ') for e in exc.errors(include_url=False)))
        was_confirmed=report.get('confirmationStatus')=='confirmed'
        if was_confirmed:
            history=list(report.get('confirmationHistory',[]))
            history.append({k:report.get(k) for k in ('confirmationSource','confirmedBy','confirmedAt','reportVersion')})
            report['confirmationHistory']=history
            report['confirmationStatus']='pending'
            for key in ('confirmationSource','confirmedBy','confirmedAt'):report.pop(key,None)
        before = {key: report.get(key) or '' for key, _ in FOUND}
        # An extra field the form did not send stays as it was: an older page cannot wipe a DOI by saving.
        report.update(data.model_dump(exclude={'revision', *(k for k in EXTRA_FIELDS if k not in data.model_fields_set)}))
        report.pop('statusAssumed', None)   # a person has now seen the status
        if data.type != 'Paper':
            for key in (*EXTRA_FIELDS, 'doiSource', 'refSource', 'doiFoundAt', 'foundBy'):
                report.pop(key, None)
        else:
            for key, mark in FOUND:
                if (report.get(key) or '') != before[key]:
                    # Typed (or cleared) by a person: no longer the lookup's guess.
                    if report[key]:
                        report[mark] = 'manual'
                    else:
                        report.pop(mark, None)
                elif report.get(key) and report.get(mark) == 'auto':
                    report[mark] = 'checked'   # saved by a person who saw it
        report.update(issues=[], warnings=[], missingFields=[], invalidFields=[],
                      isValid=True, reportVersion=data.revision+1,
                      adminEditedAt=store.now(), adminEditedBy=admin)
        if data.type in ('Paper', 'Đề tài'):
            values = {k: getattr(data, k) for k in intake.FIELDS}
            try:
                work = WorkReport.model_validate({'report_type': data.type, **values})
                report.update({k: getattr(work, k) for k in intake.FIELDS})
            except ValidationError as exc:
                report['isValid'] = False
                for error in exc.errors(include_url=False, include_context=False):
                    key = error['loc'][0]
                    label = LABELS.get(key, key)
                    if not values.get(key):
                        report['missingFields'].append(label)
                    else:
                        report['invalidFields'].append({'field':label,'value':values.get(key),'reason':error['msg']})
                    report['issues'].append(f"{label}: {error['msg']}")
            report['memberIds'] = [m['id'] for m in resolve_members(data.authors)]
            report['mappingEvidence'] = member_matches(data.authors, 'Admin All authors')
            report['monthlyTasks'] = None
            report['reportPeriod'] = None
            if report['memberId'] not in report['memberIds']:
                report['memberId'] = None
                report['issues'].append('Chưa xác định người phụ trách trong danh sách tác giả.')
            report['warnings'] = ['Index/Ranking là thông tin khai báo, chưa xác minh bên ngoài.']
        else:
            report['memberIds'] = sorted(set(data.memberIds + ([data.memberId] if data.memberId else [])))
            report['mappingEvidence'] = []
            report['warnings'] = ['Thành viên do admin lựa chọn.']
            for key in ('status', 'authors', 'venue', 'role', 'ranking', 'index'):
                report[key] = ''
            if data.type == 'Báo cáo tháng':
                report['monthlyTasksVersion']=2
                report['monthlyTasks'] = data.monthlyTasks.model_dump() if data.monthlyTasks else {'done':None,'planned':None}
                report['reportPeriod'] = report['date'][:7]
            else:
                report['monthlyTasks'] = None
                report['reportPeriod'] = None
        if not report['memberIds']:
            report['issues'].append('Chưa xác định thành viên lab.')
            if data.type == 'Báo cáo tháng':
                report['isValid'] = False
        report['index'] = report['index'] or None
        assume_status(report)
        row = conn.execute(select(store.intakes).where(
            store.intakes.c.report_id == ident, store.intakes.c.status != 'cancelled')).mappings().first()
        if row and data.type == 'Paper':
            row = dict(row)
            fields = {k: report.get(k) or '' for k in intake.FIELDS}
            # A pending public form stays accessible, but stale submissions fail.
            conn.execute(update(store.intakes).where(store.intakes.c.id == row['id']).values(
                fields=fields, original=report, revision=row['revision']+1,
                status='pending' if was_confirmed else row['status'],confirmed_at=None if was_confirmed else row['confirmed_at']))
            outgoing = conn.execute(select(store.outbox).where(store.outbox.c.id == row['id'])).mappings().first()
            if outgoing and outgoing['status'] in ('pending', 'retry'):
                row.update(fields=fields, original=report)
                payload = intake.mail_content(row, outgoing['payload']['link'])
                if 'delivery_id' in outgoing['payload']:
                    payload['delivery_id'] = outgoing['payload']['delivery_id']
                conn.execute(update(store.outbox).where(store.outbox.c.id == row['id'],
                    store.outbox.c.status.in_(['pending','retry'])).values(payload=payload))
        elif data.type != 'Paper':
            cancel_intakes(conn, ident)
            for key in ('confirmationStatus','confirmedAt','intakeId','receiptIssue'):
                report.pop(key, None)
        monthly_receipts.revise(conn, report)
        conn.execute(update(store.reports).where(store.reports.c.id == ident).values(payload=report))
    return {'report': report}


def sent_by(report, member_id):
    """The member who sent it: the From address of the mail (not a co-author named in it), or the owner of the link it was
    typed in."""
    if report.get('source') == 'manual':
        return report.get('memberId') == member_id
    return any(hit['member']['id'] == member_id for hit in sender_matches(report.get('sender') or ''))


def touched_by_admin(report, username):
    """An admin who edited or confirmed it has checked it: it is no longer a mail the system took in by itself."""
    return report.get('confirmationSource') == 'admin' or report.get('adminEditedBy') not in (None, username)


def member_may_delete(report, member_id, username):
    return sent_by(report, member_id) and not touched_by_admin(report, username)


def delete(ident, revision, admin, member_id=None):
    with store.mutation() as conn:
        report = current(conn, ident, revision)
        if member_id is not None:
            if not sent_by(report, member_id):
                raise HTTPException(403, 'Bạn chỉ xóa được báo cáo do chính bạn gửi.')
            if touched_by_admin(report, admin):
                raise HTTPException(409, 'Admin đã sửa hoặc xác nhận báo cáo này. Nhờ admin xóa giúp.')
        report.update(deletedAt=store.now(), deletedBy=admin, reportVersion=revision+1)
        cancel_intakes(conn, ident)
        monthly_receipts.revise(conn, report)
        conn.execute(update(store.reports).where(store.reports.c.id == ident).values(payload=report))
    return {'deleted': True}


def deleted():
    """Deleted reports, the latest first, for an admin who may bring one back."""
    with store.engine.connect() as conn:
        rows = conn.execute(select(store.reports.c.payload).where(store.reports.c.mailbox == mailbox())).scalars().all()
    return sorted((r for r in rows if r.get('deletedAt')), key=lambda r: r['deletedAt'], reverse=True)


def restore(ident, revision, admin):
    """Undo a deletion: the report counts again. Mails the deletion cancelled (receipt, confirmation link) stay cancelled."""
    with store.mutation() as conn:
        row = conn.execute(select(store.reports.c.payload).where(
            store.reports.c.id == ident, store.reports.c.mailbox == mailbox())).scalar_one_or_none()
        if not row or not row.get('deletedAt'):
            raise HTTPException(404, 'Báo cáo này không còn trong danh sách đã xóa.')
        if row.get('reportVersion', 0) != revision:
            raise HTTPException(409, 'Báo cáo vừa được thay đổi. Tải lại danh sách rồi thử lại.')
        report = dict(row)
        history = list(report.get('deletionHistory', []))
        history.append({'deletedAt': report.pop('deletedAt'), 'deletedBy': report.pop('deletedBy', None),
                        'restoredAt': store.now(), 'restoredBy': admin})
        report.update(deletionHistory=history, reportVersion=revision+1)
        conn.execute(update(store.reports).where(store.reports.c.id == ident).values(payload=report))
    return {'report': report}
