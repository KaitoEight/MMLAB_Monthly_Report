"""University report from the month's declared results, omitting empty metrics.

Paper totals come from unique works in the editable monthly body, not the old
Accepted-only counters. This projection does not change source publication status.
"""
import re
from collections import Counter

from mmlab_pipeline.members import fold
from monthly_layout import paired_report
from school_report import filtered_body
from monthly_assembly import WON
from school_statistics import summarize, paper_entries

CONFERENCE_RANKS = ('A*', 'A', 'B', 'C', 'C-UNRANKED')
JOURNAL_RANKS = ('Q1', 'Q2', 'Q3', 'Q4', 'Q-UNRANKED')
RANK_LABELS = {'C-UNRANKED': 'Scopus', 'Q-UNRANKED': 'Q-Unranked'}


def _evidence(report):
    source = paired_report(report)
    # The school form is monthly even when the reference statistics show a year.
    summary = summarize({**source, 'paperScope': 'month'})
    done, planned = Counter(), Counter()
    for phase, target in (('a', done), ('b', planned)):
        for item in summary['metrics'][phase]:
            target[(item['category'], item['action'], item['group'])] += item['count']
    return source, done, planned


def _sum(totals, category, action, predicate=lambda _: True):
    return sum(n for (kind, verb, group), n in totals.items()
               if kind == category and verb == action and predicate(group))


def _milestones(totals):
    return sum(n for (kind, action, _), n in totals.items()
               if kind == 'ncs' and action not in ('mới', 'nộp hồ sơ'))


def _paper_result_lines(body):
    rows = [
        line.removeprefix('KPI bài báo: ')
        for line in filtered_body(body).splitlines()
        if line.startswith('KPI bài báo: ')
    ]

    counts = Counter()
    unclassified = 0

    for entry in paper_entries(rows).values():
        ranks = entry['ranks']

        if ranks and ranks <= set(CONFERENCE_RANKS):
            kind = 'conference'
        elif ranks and ranks <= set(JOURNAL_RANKS):
            kind = 'journal'
        else:
            unclassified += 1
            continue

        rank = (
            next(iter(ranks))
            if len(ranks) == 1 else 'Chưa thống nhất hạng'
        )

        index = ''
        if kind == 'journal':
            index = '/'.join(
                label for key, label in (
                    ('isi', 'ISI'),
                    ('scopus', 'Scopus'),
                )
                if key in entry['indices']
            )

        counts[(kind, rank, index)] += 1

    lines = []
    for kind, order in (
        ('conference', CONFERENCE_RANKS),
        ('journal', JOURNAL_RANKS),
    ):
        for rank in (*order, 'Chưa thống nhất hạng'):
            for index in ('', 'ISI', 'Scopus', 'ISI/Scopus'):
                n = counts[(kind, rank, index)]
                if not n:
                    continue

                if kind == 'conference':
                    label = (
                        'Scopus' if rank == 'C-UNRANKED'
                        else f'{rank}'
                    )
                    text = f'Được chấp nhận {n:02d} bài báo hội nghị rank {label}'
                else:
                    label = ' '.join(filter(None, (index, rank)))
                    text = f'Được chấp nhận {n:02d} bài báo tạp chí {label}'

                lines.append(text)

    if unclassified:
        lines.append(
            f'Ghi nhận {unclassified:02d} bài báo '
            'chưa xác định loại hội nghị/tạp chí'
        )

    return lines
    
def _activities(body):
    """Count explicit completed seminar/award entries, never plans or attendance."""
    found = Counter()
    heading = ''
    seen = set()
    for line in body.splitlines():
        line = line.strip()
        if line.endswith(':') and ' — ' not in line:
            heading = fold(line)
            continue
        value = fold(line)
        if re.search(r'\(nguon: [^\n]+\)\s*$', value):
            continue
        kind = 'seminar' if value.startswith('seminar:') else 'award' if value.startswith('giai thuong:') else ''
        if not kind and heading.startswith('seminar') and re.search(r'\b(?:da bao cao|da thuc hien bao cao)\b', value):
            kind = 'seminar'
        if not kind and heading.startswith('giai thuong') and re.search(r'\b(?:dat thanh tich|' + WON + r')\b', value):
            kind = 'award'
        if kind and value not in seen:
            found[kind] += 1
            seen.add(value)
    return found


def computed_sections(report):
    source, done, planned = _evidence(report)
    result = {}

  
    for phase, totals in (('a', done), ('b', planned)):
        lines = (
            _paper_result_lines(source['sections'].get('a1', ''))
            if phase == 'a' else []
        )

        for category in ('paper', 'project', 'ncs'):
            for (kind, action, group), n in sorted(totals.items()):
                if kind != category or n <= 0:
                    continue

                if kind == 'paper':
                    if action != 'nộp':
                        continue
                    noun = group.replace(
                        'bài tạp chí', 'bài báo tạp chí'
                    )
                    verb = 'Đã' if phase == 'a' else 'Sẽ'
                    text = f'{verb} nộp {n:02d} {noun}'

                elif kind == 'project':
                    prefix = 'Hoàn tất' if phase == 'a' else 'Sẽ'
                    level = f' cấp {group}' if group else ''
                    text = (
                        f'{prefix} {action} {n:02d} '
                        f'đề tài NCKH{level}'
                    )

                elif action == 'mới':
                    text = f'{n:02d} NCS mới được công nhận'

                elif action == 'nộp hồ sơ':
                    text = f'{n:02d} NCS sẽ nộp hồ sơ'

                else:
                    verb = (
                        'đã hoàn thành giai đoạn'
                        if phase == 'a' else 'sẽ'
                    )
                    text = f'{n:02d} NCS {verb} {action}'

                lines.append(text)

        if phase == 'a':
            activities = _activities(
                source['sections'].get('a1', '')
            )
            if activities['seminar']:
                lines.append(
                    f"Đã thực hiện báo cáo "
                    f"{activities['seminar']:02d} "
                    "seminar học thuật tại PTN"
                )
            if activities['award']:
                lines.append(
                    f"Đã đạt {activities['award']:02d} giải thưởng"
                )

        result[phase + '1'] = result[phase + '2'] = '\n'.join(lines)

    return result
    
    def add(lines, count, text):
        if count > 0:
            lines.append(text.format(n=f'{count:02d}'))

    # Submission declarations are events reported in Đã/Sẽ. Legacy status-only
    # counters are not added to the publication catalog, preventing double sums.
    for totals, lines, verb in ((done, a, 'Đã'), (planned, b, 'Sẽ')):
        add(lines, _sum(totals, 'paper', 'nộp', lambda group: 'hội nghị' in group),
            verb+' nộp {n} bài báo hội nghị rank A*/A/B/C/Scopus')
        add(lines, _sum(totals, 'paper', 'nộp', lambda group: 'tạp chí' in group),
            verb+' nộp {n} bài báo tạp chí ISI/Scopus Q1/Q2/Q3/Q4')
    for action in ('đăng ký', 'nghiệm thu'):
        add(a, _sum(done, 'project', action),
            'Hoàn tất '+action+' {n} đề tài NCKH cấp cơ sở/cấp ĐHQG/NAFOSTED')
        add(b, _sum(planned, 'project', action),
            'Sẽ '+action+' {n} đề tài NCKH cấp cơ sở/cấp ĐHQG/NAFOSTED')
    stages = 'nhập học/ báo cáo CĐ 1/ báo cáo CĐ 2/ báo cáo CĐ 3/ báo cáo TLTQ/ báo cáo Seminar/ báo cáo ĐVCM/ báo cáo Cấp Trường'
    add(a, _milestones(done), '{n} NCS đã hoàn thành giai đoạn '+stages)
    add(b, _milestones(planned), '{n} NCS sẽ '+stages)
    add(a, activities['seminar'], 'Đã thực hiện báo cáo {n} seminar học thuật tại PTN')
    add(a, activities['award'], 'Đã đạt thành tích giải thưởng {n}')
    return {key: '\n'.join(a if key.startswith('a') else b) for key in ('a1', 'a2', 'b1', 'b2')}


def form_sections(report):
    """Computed school text, except phases the director edited by hand in the preview."""
    result = computed_sections(report)
    for phase, edit in (report.get('schoolEdit') or {}).items():
        result[phase + '1'] = result[phase + '2'] = '\n'.join(edit['lines'])
    return result


def school_drift(report):
    """True for each hand-edited phase whose computed text changed since the edit."""
    computed = computed_sections({**report, 'schoolEdit': None})
    return {phase: computed[phase + '1'].splitlines() != edit.get('base', [])
            for phase, edit in (report.get('schoolEdit') or {}).items()}
