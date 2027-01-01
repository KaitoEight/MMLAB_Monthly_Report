"""Word-like edits made directly on the rendered preview."""
import re
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from mmlab_pipeline.members import DIRECTORY, normalized_name
from monthly_assembly import TOPICS
from school_form import computed_sections
import monthly_service
import store

def names():
    return {normalized_name(alias): m['id'] for m in DIRECTORY for alias in (m['name'], m['email'], *m['aliases'])}


def member_name():
    return {m['id']: m['name'] for m in DIRECTORY}
BULLET = re.compile(r'^(\s*[*•+]\s+)?\s*(.*?)\s*$')
SUFFIX = re.compile(r'\s+\(([^()]*)\)\s*$')
KEYS = {'done': 'a1', 'planned': 'b1'}
STALE = 'Dòng này đã thay đổi ở phiên khác. Mở lại xem trước rồi sửa lại.'


class LineEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    op: Literal['replace', 'add']
    phase: Literal['done', 'planned']
    memberId: int | None = None
    old: str = Field(default='', max_length=2000)
    new: str = Field(default='', max_length=2000)


class SchoolEdit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    phase: Literal['a', 'b']
    lines: list[str] | None = Field(default=None, max_length=200)  # None restores the computed text


def split_line(raw):
    """Same reading of a source line as discussion_report.by_member."""
    bullet, text = BULLET.match(raw).groups()
    owners, suffix = [], ''
    if text and text.rstrip(':') not in TOPICS:
        found = SUFFIX.search(text)
        if found:
            ids = [names().get(normalized_name(part)) for part in re.split(r'[,;]', found[1])]
            if ids and all(ids):
                owners, suffix, text = list(dict.fromkeys(ids)), text[found.start():], text[:found.start()].rstrip()
    return bullet or '', text, owners, suffix


def one_line(text):
    return re.sub(r'\s+', ' ', text).strip()


def apply_line(body, edit):
    old, new = one_line(edit.old), one_line(edit.new)
    lines = body.splitlines()
    if edit.op == 'add':
        if not new:
            raise HTTPException(422, 'Dòng mới đang trống.')
        entry = new + (f' ({member_name()[edit.memberId]})' if edit.memberId else '')
        # Before the first topic heading, so the new line is not classified by an unrelated heading.
        at = next((i for i, raw in enumerate(lines) if raw.strip().rstrip(':') in TOPICS), len(lines))
        return '\n'.join([*lines[:at], entry, *lines[at:]])
    out, found = [], False
    for raw in lines:
        bullet, text, owners, suffix = split_line(raw)
        mine = text == old and ((edit.memberId in owners) if edit.memberId else not owners)
        if not mine:
            out.append(raw)
            continue
        found = True
        if new == old:
            out.append(raw)
        elif new:
            out.append(bullet + new + (' ' + suffix.strip() if suffix else ''))
        else:
            rest = [i for i in owners if i != edit.memberId]
            if rest:  # A shared line only loses this member; the others keep it.
                out.append(bullet + text + ' (' + ', '.join(member_name()[i] for i in rest) + ')')
    if not found:
        raise HTTPException(409, STALE)
    return '\n'.join(out)


def edit_line(period, data):
    if data.memberId is not None and data.memberId not in member_name():
        raise HTTPException(422, 'Thành viên không tồn tại.')
    report = monthly_service.read_draft(period)
    if data.revision != report['revision']:
        raise HTTPException(409, STALE)
    key = KEYS[data.phase]
    sections = {k: report['sections'].get(k, '') for k in ('a1', 'b1')}
    sections[key] = apply_line(sections[key], data)
    return monthly_service.save_draft(period, monthly_service.DraftEdit(
        revision=report['revision'], strategyLabel=report['strategyLabel'],
        signatory=report['signatory'], sections=sections))


def save_school(period, data):
    with store.mutation() as conn:
        report = monthly_service.read_draft(period, conn)
        if data.revision != report['revision']:
            raise HTTPException(409, STALE)
        edits = dict(report.get('schoolEdit') or {})
        computed = computed_sections({**report, 'schoolEdit': None})[data.phase + '1'].splitlines()
        lines = [one_line(line) for line in data.lines or [] if one_line(line)]
        if data.lines is None or lines == computed:
            edits.pop(data.phase, None)
        else:
            edits[data.phase] = {'lines': lines, 'base': computed}
        report['schoolEdit'] = edits
        report['revision'] += 1
        monthly_service._persist(conn, report)
    return report
