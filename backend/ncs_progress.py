"""Where each NCS stands on the way to the doctorate, kept by the NCS themselves (and by the admins).

The school's form only asks for counts per stage and the monthly e-mails are free text, so nothing in the mail says which
step a named person has reached. The lab keeps that here, one record per NCS: when they started, their own list of steps
(the ten usual ones by default; a step can be dropped, added or moved, since programmes differ) and the state of each step:
done, in progress or not done. A step a person does not have is removed from their list.
"""
import json
import logging
import os
import re
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import Column, Integer, JSON, String, Table, inspect, select, text
import store
from mmlab_pipeline.members import DIRECTORY

log = logging.getLogger('mmlab.ncs')
VN = timezone(timedelta(hours=7))
# (id, label). The order is the order of the doctorate.
STEPS = (
    ('hoc-phan-bo-sung', 'Học phần bổ sung'),
    ('chuyen-de-1', 'Báo cáo chuyên đề 1'),
    ('chuyen-de-2', 'Báo cáo chuyên đề 2'),
    ('chuyen-de-3', 'Báo cáo chuyên đề 3'),
    ('tieu-luan-tong-quan', 'Báo cáo tiểu luận tổng quan'),
    ('seminar-1', 'Seminar 1'),
    ('seminar-2', 'Seminar 2'),
    ('bao-ve-don-vi-chuyen-mon', 'Bảo vệ đơn vị chuyên môn'),
    ('phan-bien-kin', 'Phản biện kín'),
    ('bao-ve-cap-truong', 'Bảo vệ cấp trường'),
)
STEP_IDS = [step_id for step_id, _ in STEPS]
LABELS = dict(STEPS)
CUSTOM_ID = re.compile(r'custom-[a-z0-9]{4,24}')
MAX_STEPS = 20
STATES = ('doing', 'done')      # a step that is not listed is not done yet
CONTROL = re.compile(r'[\x00-\x1f\x7f]')

records = Table('ncs_records', store.meta, Column('member_id', Integer, primary_key=True), Column('started_on', String),
                Column('steps', JSON, nullable=False), Column('courses', JSON, nullable=False),   # no longer used, kept empty
                Column('pipeline', JSON),   # [{id, label}] in the person's order; empty means the ten usual steps
                Column('revision', Integer, nullable=False), Column('updated_by', String, nullable=False), Column('updated_at', String, nullable=False))


class ConflictError(Exception):
    pass


def ncs_members():
    """Everyone in the lab, the teacher included, has a row; NCS_EXCLUDED (sign-in names) leaves people out."""
    excluded = {name.strip() for name in os.getenv('NCS_EXCLUDED', '').split(',') if name.strip()}
    return [m for m in DIRECTORY if m['email'].split('@', 1)[0] not in excluded]


def clean(value, limit):
    return CONTROL.sub(' ', str(value or '')).strip()[:limit]


def default_pipeline():
    return [{'id': step_id, 'label': label} for step_id, label in STEPS]


def check_pipeline(pipeline):
    """The person's own steps: usual ones keep their name, extra ones (custom-…) need a name; no step twice."""
    if pipeline is None:
        return default_pipeline()
    if not 1 <= len(pipeline) <= MAX_STEPS:
        raise ValueError(f'Cần từ 1 đến {MAX_STEPS} bước.')
    cleaned, seen = [], set()
    for step in pipeline:
        step_id = step['id']
        if step_id in seen:
            raise ValueError('Một bước bị lặp lại.')
        seen.add(step_id)
        if step_id in LABELS:
            cleaned.append({'id': step_id, 'label': LABELS[step_id]})
        elif CUSTOM_ID.fullmatch(step_id):
            label = clean(step.get('label'), 60)
            if not label:
                raise ValueError('Bước tự thêm cần có tên.')
            cleaned.append({'id': step_id, 'label': label})
        else:
            raise ValueError('Bước không hợp lệ.')
    return cleaned


def check(started_on, steps, pipeline=None):
    """Returns the cleaned (started_on, steps, pipeline) or raises ValueError with a message for the person editing.
    States of steps that are not in the person's list are dropped: removing a step removes its state."""
    if started_on is not None:
        try:
            day = date.fromisoformat(started_on)
        except ValueError:
            raise ValueError('Ngày bắt đầu không hợp lệ.')
        if not date(1990, 1, 1) <= day <= date.today() + timedelta(days=366):
            raise ValueError('Ngày bắt đầu nằm ngoài khoảng hợp lý.')
        started_on = day.isoformat()
    pipeline = check_pipeline(pipeline)
    order = [step['id'] for step in pipeline]
    if not set(steps.values()) <= set(STATES) or not all(step_id in LABELS or CUSTOM_ID.fullmatch(step_id) for step_id in steps):
        raise ValueError('Bước hoặc trạng thái không hợp lệ.')
    return started_on, {step_id: steps[step_id] for step_id in order if step_id in steps}, pipeline


def summary(steps, pipeline):
    """Steps done, out of the person's own steps."""
    finished = sum(1 for step in pipeline if steps.get(step['id']) == 'done')
    return {'finished': finished, 'total': len(pipeline), 'percent': round(100 * finished / len(pipeline)) if pipeline else 0}


def row(member, record, editable, papers=None):
    steps = dict(record['steps']) if record else {}
    pipeline = list(record['pipeline']) if record and record.get('pipeline') else default_pipeline()
    return {'memberId': member['id'], 'name': member['name'], 'email': member['email'], 'editable': editable,
            'pipeline': pipeline,
            'publications': (papers or {}).get(member['id'], empty_counts()),
            'startedOn': record['started_on'] if record else None, 'steps': steps,
            'revision': record['revision'] if record else 0,
            'updatedBy': record['updated_by'] if record else None, 'updatedAt': record['updated_at'] if record else None,
            **summary(steps, pipeline)}


JOURNAL = ('Q1', 'Q2', 'Q3', 'Q4')
CONFERENCE = ('A*', 'A', 'B', 'C')


def empty_counts():
    return {'journal': {rank: 0 for rank in JOURNAL}, 'conference': {rank: 0 for rank in CONFERENCE},
            'journalUnranked': 0, 'conferenceUnranked': 0, 'unknown': 0, 'total': 0}


def publications():
    """Papers credited to each member, counted once per work (the same title from several e-mails is one paper), by rank.
    Counted like the KPI page: every credited paper, whatever its status."""
    import member_policy
    from sheet_export import work_key
    reports, _ = store.read_reports()
    works = {}
    for report in map(member_policy.report_view, reports):
        if report['type'] != 'Paper' or not report.get('kpiEligible'):
            continue
        for member_id in report.get('kpiMemberIds') or []:
            entry = works.setdefault((member_id, work_key(report)), '')
            rank = re.sub(r'\s+', '-', (report.get('ranking') or '').strip().upper())
            if not entry and rank:
                works[(member_id, work_key(report))] = rank
    counts = {}
    for (member_id, _), rank in works.items():
        c = counts.setdefault(member_id, empty_counts())
        c['total'] += 1
        if rank in JOURNAL:
            c['journal'][rank] += 1
        elif rank in CONFERENCE:
            c['conference'][rank] += 1
        elif rank == 'Q-UNRANKED':
            c['journalUnranked'] += 1
        elif rank == 'C-UNRANKED':
            c['conferenceUnranked'] += 1
        else:
            c['unknown'] += 1
    return counts


def read(member_ids=None, editable=lambda member_id: False):
    """One row per NCS (only the given members when asked), in the lab's order."""
    with store.engine.connect() as conn:
        found = {r['member_id']: r for r in conn.execute(select(records)).mappings()}
    papers = publications()
    return [row(m, found.get(m['id']), editable(m['id']), papers) for m in ncs_members() if member_ids is None or m['id'] in member_ids]


def ensure_columns():
    """Columns added after the table was first created (create_all does not alter an existing table)."""
    with store.engine.connect() as conn:
        have = {c['name'] for c in inspect(conn).get_columns('ncs_records')}
    if 'pipeline' not in have:
        with store.engine.begin() as conn:
            conn.exec_driver_sql('ALTER TABLE ncs_records ADD COLUMN pipeline JSON')


def save(member_id, revision, started_on, steps, user, editable=lambda member_id: True, pipeline=None):
    """Replaces the whole record. `revision` is the one the editor saw; someone else having saved meanwhile is a conflict."""
    member = next((m for m in ncs_members() if m['id'] == member_id), None)
    if member is None:
        raise LookupError('Không có NCS này.')
    now = datetime.now(VN).isoformat(timespec='seconds')
    with store.mutation() as conn:
        old = conn.execute(select(records.c.revision, records.c.pipeline).where(records.c.member_id == member_id)).mappings().first()
        current = old['revision'] if old else 0
        if current != revision:
            raise ConflictError('Có người vừa sửa tiến độ này. Tải lại trang rồi sửa lại.')
        if pipeline is None and old and old['pipeline']:
            pipeline = old['pipeline']          # a save that does not mention the steps keeps the person's own list
        started_on, steps, pipeline = check(started_on, steps, pipeline)
        stored_pipeline = None if pipeline == default_pipeline() else pipeline   # the usual ten steps are not stored
        values = dict(started_on=started_on, steps=steps, courses=[], pipeline=stored_pipeline, revision=current + 1,
                      updated_by=user, updated_at=now)
        stmt = store.insert(records).values(member_id=member_id, **values)
        conn.execute(stmt.on_conflict_do_update(index_elements=['member_id'], set_=values))
    log.info('%s saved the NCS record of %s (revision %s)', user, member['email'], current + 1)
    return next(r for r in read({member_id}, editable))


def migrate_old():
    """The first version kept a single "current step" per NCS in `ncs_progress`; carry such rows over once."""
    with store.engine.connect() as conn:
        if 'ncs_progress' not in inspect(conn).get_table_names():
            return 0
        old = conn.execute(text('select member_id, current, skipped, updated_by, updated_at from ncs_progress')).mappings().all()
    moved = 0
    with store.mutation() as conn:
        have = {r for r in conn.execute(select(records.c.member_id)).scalars()}
        for r in old:
            if r['member_id'] in have:
                continue
            current, skipped = r['current'], r['skipped'] if isinstance(r['skipped'], list) else json.loads(r['skipped'] or '[]')
            steps, pipeline = {}, [step for step in default_pipeline() if step['id'] not in skipped]
            for index, step_id in enumerate(STEP_IDS):
                if step_id in skipped:
                    continue
                if current is not None and index < current:
                    steps[step_id] = 'done'
                elif current is not None and index == current:
                    steps[step_id] = 'doing'
            conn.execute(store.insert(records).values(member_id=r['member_id'], started_on=None, steps=steps, courses=[], pipeline=None if len(pipeline) == len(STEPS) else pipeline, revision=1,
                                                      updated_by=r['updated_by'], updated_at=r['updated_at']))
            moved += 1
    return moved


def drop_skipped():
    """"Bỏ qua" was a state of the first step until 2026-10; a skipped step is now a step the person does not have."""
    changed = 0
    with store.mutation() as conn:
        for r in conn.execute(select(records)).mappings().all():
            skipped = {step_id for step_id, state in (r['steps'] or {}).items() if state not in STATES}
            if not skipped:
                continue
            pipeline = [step for step in (r['pipeline'] or default_pipeline()) if step['id'] not in skipped]
            steps = {step_id: state for step_id, state in r['steps'].items() if step_id not in skipped}
            conn.execute(records.update().where(records.c.member_id == r['member_id']).values(
                steps=steps, pipeline=pipeline or None, courses=[], revision=r['revision'] + 1))
            changed += 1
    return changed
