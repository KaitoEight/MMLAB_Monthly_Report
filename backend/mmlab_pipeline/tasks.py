"""Conservative repair of line wrapping; no completion of missing prose."""
import re
import unicodedata
from datetime import date
from .members import DIRECTORY, normalized_name

BULLET=re.compile(r'^(?:[-*•+]\s+|\d+[.)]\s+)')
DATE_PREFIX=re.compile(r'^(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}(?:\s*[-–]\s*\d{1,2})?/\d{1,2}(?:/\d{4})?)(?:\s*[,;:]\s*|\s+)(?P<text>.+)$')
# Only clear grammatical continuations. Independent actions remain separate.
CONTINUATION=re.compile(r'^(?:tạp chí\b|hội nghị[, ]|trong\b|với\b|về\b|cho\b|của\b|và\b|để\b|bài toán\b|track\b)',re.I)
def signature_names():
    return {normalized_name(name) for member in DIRECTORY for name in [member['name'],*member['aliases']]}
AFFILIATION=re.compile(r'^(?:University of Information Technology.*|Vietnam National University.*|'
                       r'Ho Chi Minh City.*|Minh City[.,]?|Viet\s*Nam[.,]?|'
                       r'(?:Email|Phone|Tel|Website)\s*:.*|https?://\S+|[^\s@]+@[^\s@]+)$',re.I)


MOBILE_FOOTER=re.compile(r'^(?:sent from my (?:iphone|ipad|android|phone|mobile)\b.*|get outlook for (?:ios|android)\b.*|'
                         r'gửi từ (?:iphone|ipad|điện thoại)\b.*)$',re.I)


def is_signature_line(text):
    """A line holding only a lab member's name (or a mail-app footer) is a signature, never a task.
    A trailing colon is kept out on purpose: "Tên:" can head a list of that member's tasks."""
    value=BULLET.sub('',str(text).strip()).strip().rstrip('.,;!').strip()
    return bool(value) and (normalized_name(value) in signature_names() or bool(MOBILE_FOOTER.fullmatch(value)))


def without_signature(values):
    rows=[]
    for value in values or []:
        raw=value.get('content','') if isinstance(value,dict) else str(value)
        when=value.get('date','') if isinstance(value,dict) else ''
        rows.extend({'date':when if i==0 else '', 'content':line}
                    for i,line in enumerate(raw.splitlines()))
    for i,row in enumerate(rows):
        tail=[r['content'].strip() for r in rows[i+1:] if r['content'].strip()]
        if (not row['date'] and normalized_name(row['content']) in signature_names()
                and tail and re.match(r'^University of Information Technology\b',tail[0],re.I)
                and all(not r['date'] for r in rows[i+1:])
                and all(AFFILIATION.fullmatch(line) for line in tail)):
            rows=rows[:i]  # the name starts a signature block that runs to the end
            break
    return [row for row in rows if row['date'] or not is_signature_line(row['content'])]


def without_signature_items(values):
    """Drop signature lines from stored tasks as they are (no re-wrapping), for display of existing records."""
    if values is None:return None
    out=[]
    for value in values:
        dated=isinstance(value,dict) and value.get('date')
        raw=value.get('content','') if isinstance(value,dict) else str(value)
        lines=raw.splitlines()
        kept=lines if dated else [line for line in lines if not is_signature_line(line)]
        if len(kept)==len(lines):out.append(value)
        elif any(line.strip() for line in kept):
            text='\n'.join(kept)
            out.append({**value,'content':text} if isinstance(value,dict) else text)
    return out


def display_date(value):
    s=value.strip()
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}',s):return date.fromisoformat(s).strftime('%d/%m/%Y')
        if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}',s):
            d,m,y=map(int,s.split('/'));return date(y,m,d).strftime('%d/%m/%Y')
    except ValueError:pass
    return s


def clean_text(value):
    s=re.sub(r'\s+',' ',value).strip()
    # An explicit, narrow typo alias. No fuzzy rewriting of scientific names.
    return re.sub(r'\bkhoa họca\b','khoa học',s)


def task_key(task):
    text=unicodedata.normalize('NFC',task['content']).casefold().rstrip(' .;')
    return (display_date(task['date']),text)


def repair_tasks(values, *, join_wrapped=True, join_fragments=None, strip_signatures=True):
    """Accept stored task dictionaries or raw lines. Preserve distinct dates/bullets."""
    if join_fragments is None:join_fragments=join_wrapped
    if strip_signatures:values=without_signature(values)
    assembled=[]
    for value in values or []:
        raw=value.get('content','') if isinstance(value,dict) else str(value)
        explicit_date=value.get('date','') if isinstance(value,dict) else ''
        for i, line in enumerate(raw.splitlines()):
            line=re.sub(r'\\([()])',r'\1',line.strip())
            marked=bool(BULLET.match(line));line=BULLET.sub('',line).strip()
            when=explicit_date if i==0 else ''
            match=DATE_PREFIX.match(line)
            if not when and match:when,line=match['date'],match['text']
            line=clean_text(line)
            closes_quote=bool(assembled and ((assembled[-1]['content'].count('"')%2 and '"' in line)
                              or (assembled[-1]['content'].count('“')>assembled[-1]['content'].count('”') and '”' in line)))
            closes_paren=bool(assembled and ')' in line
                              and assembled[-1]['content'].count('(')>assembled[-1]['content'].count(')')
                              and line.count(')')>line.count('(')
                              and not re.match(r'^(?:Nộp|Hoàn thành|Thực hiện|Chuẩn bị|Tiếp tục|Hướng dẫn|Tham gia|Báo cáo|Submit|Review)\b',line,re.I))
            soft_wrap=bool(assembled
                           and re.search(r'\b\w+-(?:driven|based|guided|aware|conditioned)$',assembled[-1]['content'],re.I)
                           and re.fullmatch(r'[A-Z][A-Za-z -]{1,100}',line)
                           and len(line.split())<=6
                           and not re.match(r'^(?:Submit|Review|Continue|Prepare|Attend)\b',line))
            can_join=(join_wrapped and (CONTINUATION.match(line) or closes_quote)) or (join_fragments and (closes_paren or soft_wrap))
            if assembled and not marked and not when and can_join:
                assembled[-1]['content']+=' '+line
            elif re.search(r'\w',line):assembled.append({'date':display_date(when),'content':line})
    # Deduplicate complete tasks, never their identical opening fragments.
    seen=set();out=[]
    for task in assembled:
        key=task_key(task)
        if key not in seen:out.append(task);seen.add(key)
    return out


def format_task(task):
    return (task['date']+': ' if task['date'] else '')+task['content']


def task_lines(value):
    return [format_task(t) for t in repair_tasks(value.splitlines())]
