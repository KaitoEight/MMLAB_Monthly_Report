"""What the school's paper form asks for beyond what a KPI mail carries: DOI, publication date, volume/pages, the PDF,
a Vietnamese title, UIT funding, a note. People add these when they have them. A DOI typed by hand is read through
doi.org, which answers for every DOI registry (Crossref, DataCite for arXiv and Zenodo, mEDRA...). The daily lookup
searches by title in Crossref, then OpenAlex; OpenAlex also knows papers that have no DOI (CVF open access, arXiv) and
gives their page, which the school accepts as the reference link. The export writes the school's own workbook."""
import io
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote
import requests
from openpyxl import load_workbook
from sqlalchemy import select, update
import app_config
import member_policy
import store
from mmlab_pipeline.members import DIRECTORY, fold
from paper_identity import paper_key

log = logging.getLogger('mmlab.doi')
VN = timezone(timedelta(hours=7))
TEMPLATE = Path(__file__).with_name('templates') / 'mau_import_bai_bao.xlsx'
CROSSREF = 'https://api.crossref.org/works'
OPENALEX = 'https://api.openalex.org/works'
DOI_ORG = 'https://doi.org'
PREPRINT = '10.48550/'   # arXiv's DOIs: the preprint, not the published paper
CSL = 'application/vnd.citationstyles.csl+json'   # what doi.org answers with for any registry
DOI = re.compile(r'10\.\d{4,9}/\S+')
STRIP = re.compile(r'^(?:https?://)?(?:dx\.)?doi\.org/|^doi:\s*', re.I)
ISO_DATE = re.compile(r'\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])')
HTTP_LINK = re.compile(r'https?://\S+')
# The fields, in the order the edit dialog shows them, with the longest text each may hold.
FIELDS = {'doi': 200, 'refUrl': 1000, 'publishedOn': 10, 'volume': 300, 'pdfUrl': 1000, 'titleVi': 10000, 'note': 3000}
EMPTY = {**{key: '' for key in FIELDS}, 'uitFunded': False}
# What the app adds to a paper and a mail never carries: a rescan of the mailbox keeps these from the stored copy.
CARRIED = (*FIELDS, 'uitFunded', 'doiSource', 'refSource', 'doiFoundAt', 'foundBy', 'doiLookupAt')
AUTO_EVERY = timedelta(days=1)      # one pass a day
RETRY_AFTER = timedelta(days=30)    # a paper not found is asked about again a month later
RETRY_LINKED = timedelta(days=90)   # one with a link but no DOI yet: IEEE and Springer add DOIs months later
MAX_PER_RUN = 20
MATCH = 0.93                        # how alike two titles must be for the lookup to trust a hit


def clean_doi(text):
    """'https://doi.org/10.1109/X' or 'doi: 10.1109/X' is the DOI 10.1109/X; anything else is refused."""
    value = STRIP.sub('', (text or '').strip()).rstrip('.')
    if not value:
        return ''
    if not DOI.fullmatch(value) or len(value) > FIELDS['doi']:
        raise ValueError('DOI phải có dạng 10.xxxx/..., ví dụ 10.1109/TIP.2026.123.')
    return value


def current(report):
    """The extra fields of a stored report, every one present."""
    return {**EMPTY, **{key: report.get(key) or ('' if key != 'uitFunded' else False) for key in EMPTY}}


def fetch_json(url):
    accept = CSL if url.startswith(DOI_ORG) else 'application/json'
    headers = {'User-Agent': f'MMLab-Reporter/1.0 (mailto:{store.mailbox()})', 'Accept': accept}
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    return response.json()


def _first(value):
    return value[0] if isinstance(value, list) and value else (value or '')


def _date_of(item):
    """[[year, month, day]], sometimes without the day or month; a bare year is too vague to keep."""
    for key in ('published-print', 'published-online', 'published', 'issued'):
        parts = (item.get(key) or {}).get('date-parts') or [[]]
        parts = parts[0] if parts else []
        if len(parts) >= 2 and parts[0] and parts[1]:
            year, month, day = int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 and parts[2] else 1
            try:
                return date(year, month, day).isoformat()
            except ValueError:
                continue
    return ''


def _volume_text(volume, issue, pages):
    parts = []
    if volume:
        parts.append(f'Vol. {volume}')
    if issue:
        parts.append(f'No. {issue}')
    if pages:
        parts.append(f'pp. {pages}')
    return ', '.join(parts)


def _volume_of(item):
    return _volume_text(item.get('volume'), item.get('issue'), item.get('page'))


def _doi_or_blank(text):
    try:
        return clean_doi(text or '')
    except ValueError:
        return ''


def details(item, source='Crossref'):
    """What a Crossref or CSL record (doi.org) says about a paper, in this app's words."""
    event = item.get('event')
    event = event.get('name', '') if isinstance(event, dict) else (event or item.get('event-title') or '')
    return {'doi': _doi_or_blank(item.get('DOI', '')), 'title': _first(item.get('title')),
            'venue': _first(item.get('container-title')) or _first(event),
            'volume': _volume_of(item), 'publishedOn': _date_of(item), 'kind': item.get('type', ''),
            'publisher': item.get('publisher', ''), 'link': '', 'pdfUrl': '', 'source': source}


def openalex_details(item):
    place = item.get('primary_location') or {}
    biblio = item.get('biblio') or {}
    first, last = biblio.get('first_page'), biblio.get('last_page')
    pages = f'{first}-{last}' if first and last and first != last else (first or '')
    doi = _doi_or_blank(item.get('doi'))
    link = place.get('landing_page_url') or ''
    published = item.get('publication_date') or ''
    return {'doi': doi, 'title': item.get('title') or item.get('display_name') or '',
            'venue': ((place.get('source') or {}).get('display_name')) or '',
            'volume': _volume_text(biblio.get('volume'), biblio.get('issue'), pages),
            'publishedOn': published if ISO_DATE.fullmatch(published) else '', 'kind': item.get('type', ''),
            'publisher': '', 'link': '' if doi or not HTTP_LINK.fullmatch(link) else link,
            'pdfUrl': place.get('pdf_url') or '', 'source': 'OpenAlex'}


def lookup(doi, fetch=None):
    """The record behind a DOI, from whichever registry issued it; None when doi.org does not know it yet."""
    try:
        data = (fetch or fetch_json)(f'{DOI_ORG}/{quote(doi, safe="/")}')
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            return None
        raise
    found = details(data.get('message') or data, 'doi.org')
    found['doi'] = found['doi'] or doi
    return found


def same_title(a, b):
    a, b = re.sub(r'\W+', ' ', fold(a)).strip(), re.sub(r'\W+', ' ', fold(b)).strip()
    return bool(a) and len(a) >= 20 and SequenceMatcher(None, a, b).ratio() >= MATCH


def search_crossref(title, fetch):
    data = fetch(f'{CROSSREF}?query.bibliographic={quote(title)}&rows=3')
    for item in (data.get('message') or {}).get('items') or []:
        found = details(item)
        if found['doi'] and same_title(title, found['title']):
            return found
    return None


def search_openalex(title, fetch):
    words = re.sub(r'[^\w\s]', ' ', title).strip()   # a comma or colon would end OpenAlex's filter
    data = fetch(f'{OPENALEX}?filter=title.search:{quote(words)}&per-page=3'
                 '&select=doi,title,publication_date,biblio,primary_location,type')
    for item in data.get('results') or []:
        found = openalex_details(item)
        if (found['doi'] or found['link']) and same_title(title, found['title']):
            return found
    return None


def search(title, fetch=None):
    """The record whose title is the same as this one, or None: Crossref first, OpenAlex when Crossref has nothing.
    Three candidates each are enough: a real hit is first or second; further down is a different paper with similar
    words. A source that fails (network, rate limit) is skipped; if every source failed the error is raised."""
    errors = []
    for index, source in enumerate((search_crossref, search_openalex)):
        if index and fetch is None:
            time.sleep(1)    # about one request a second, as both services ask
        try:
            found = source(title, fetch or fetch_json)
        except Exception as error:
            errors.append(error)
            continue
        if found:
            return found
    if len(errors) == 2:
        raise errors[-1]
    return None


def arxiv_page(doi):
    """10.48550/arXiv.2611.09200 is https://arxiv.org/abs/2611.09200, so the link does not look like a DOI."""
    return 'https://arxiv.org/abs/' + doi[len(PREPRINT):].removeprefix('arxiv.').removeprefix('arXiv.')


def filled(report, found, source):
    """The report with what the record adds: the DOI (or, lacking one, the paper's page) and the empty fields it can
    answer. Nothing a person wrote is replaced."""
    changes = {'doiFoundAt': store.now(), 'foundBy': found.get('source', 'Crossref')}
    if found.get('doi', '').lower().startswith(PREPRINT):
        # An arXiv DOI found by the lookup is kept as the arXiv page; the paper is searched again for the publisher's DOI.
        found = {**found, 'doi': '', 'link': found.get('link') or arxiv_page(found['doi'])}
    if found.get('doi'):
        changes.update(doi=found['doi'], doiSource=source)
    elif found.get('link') and not report.get('refUrl'):
        changes.update(refUrl=found['link'], refSource=source)
    for key in ('volume', 'publishedOn', 'pdfUrl'):
        if found.get(key) and not report.get(key):
            changes[key] = found[key]
    if found.get('venue') and not (report.get('venue') or '').strip():
        changes['venue'] = found['venue']
    return changes


def auto_lookup(now=None, fetch=None, limit=MAX_PER_RUN):
    """Once a day: papers of the last three years without a DOI are looked up by title. A sure match is filled in and
    marked as found automatically, so a person can still check it. A miss is tried again a month later; a paper that
    already has a link but no DOI, three months later."""
    now = (now or datetime.now(VN)).astimezone(VN)
    with store.mutation() as conn:
        last = conn.execute(select(store.workflow_settings.c.value).where(store.workflow_settings.c.key == 'doi_lookup_at')).scalar_one_or_none()
        if last and now - datetime.fromisoformat(last) < AUTO_EVERY:
            return 0
        stmt = store.insert(store.workflow_settings).values(key='doi_lookup_at', value=now.isoformat())
        conn.execute(stmt.on_conflict_do_update(index_elements=['key'], set_={'value': now.isoformat()}))
        rows = conn.execute(select(store.reports.c.id, store.reports.c.payload).where(store.reports.c.mailbox == store.mailbox())).all()
    since = (now - timedelta(days=3 * 365)).date().isoformat()
    retry = {False: (now - RETRY_AFTER).isoformat(), True: (now - RETRY_LINKED).isoformat()}
    due = [(ident, payload) for ident, payload in rows
           if payload.get('type') == 'Paper' and not payload.get('doi') and not payload.get('deletedAt')
           and payload.get('status') in ('Accepted', 'Published') and payload.get('date', '') >= since
           and (payload.get('doiLookupAt') or '') < retry[bool(payload.get('refUrl'))] and len(payload.get('title', '')) >= 20]
    found_count = 0
    for ident, payload in sorted(due, key=lambda pair: pair[1].get('date', ''), reverse=True)[:limit]:
        try:
            found = search(payload['title'], fetch)
        except Exception as error:   # the network, a rate limit: this paper waits for the next run
            log.warning('DOI lookup for %s failed: %s', ident, type(error).__name__)
            found = None
        with store.mutation() as conn:
            report = conn.execute(select(store.reports.c.payload).where(store.reports.c.id == ident)).scalar_one_or_none()
            if report is None or report.get('doi'):
                continue
            report = {**report, 'doiLookupAt': now.isoformat()}
            if found:
                changes = filled(report, found, 'auto')
                if changes.get('doi') or changes.get('refUrl'):
                    report.update(changes)
                    found_count += 1
            conn.execute(update(store.reports).where(store.reports.c.id == ident).values(payload=report))
        if fetch is None:
            time.sleep(1)
    return found_count


def carry(report, existing):
    """A mailbox rescan rebuilds an unedited report from its mail; what the lookup or a person added stays."""
    for key in CARRIED:
        if existing and key in existing and key not in report:
            report[key] = existing[key]


# ---- the school's workbook ------------------------------------------------------------------------------------------

def member_codes():
    """{member id: {'code': 'mã GV or MSSV', 'student': bool}} as admins typed them."""
    return {int(key): value for key, value in (member_policy.stored_codes() or {}).items()}


def export(reports):
    """The school's import workbook with one row per paper. A paper several members reported is one row, their codes
    side by side; the person in charge comes first because the first author is the one the KPI counts for."""
    codes, names = member_codes(), {m['id']: m['name'] for m in DIRECTORY}
    works, order = {}, []
    for report in sorted(reports, key=lambda r: r.get('date', ''), reverse=True):
        if report.get('type') != 'Paper' or report.get('deletedAt'):
            continue
        key = paper_key(report.get('title', ''), report.get('venue', ''))
        if key not in works:
            works[key] = {**report, 'people': []}
            order.append(key)
        work = works[key]
        for member_id in [report.get('memberId'), *report.get('memberIds', [])]:
            if member_id and member_id not in work['people']:
                work['people'].append(member_id)
        for field in list(FIELDS) + ['uitFunded']:
            if not work.get(field) and report.get(field):
                work[field] = report[field]
    workbook = load_workbook(TEMPLATE)
    sheet = workbook['Bài báo']
    missing = set()
    for row, key in enumerate(order, start=2):
        work = works[key]
        staff = [codes[m]['code'] for m in work['people'] if m in codes and codes[m].get('code') and not codes[m].get('student')]
        students = [codes[m]['code'] for m in work['people'] if m in codes and codes[m].get('code') and codes[m].get('student')]
        missing.update(names.get(m, str(m)) for m in work['people'] if not (m in codes and codes[m].get('code')))
        doi = work.get('doi') or ''
        values = [work.get('title', ''), work.get('date', ''), work.get('publishedOn', ''), work.get('venue', ''),
                  work.get('volume', ''), f'https://doi.org/{doi}' if doi else work.get('refUrl') or work.get('pdfUrl', ''),
                  work.get('pdfUrl', ''),
                  '; '.join(staff), '; '.join(students), work.get('authors', ''), work.get('titleVi', ''),
                  app_config.value('EXPORT_FIELD'), app_config.value('EXPORT_GROUP'), '',
                  'x' if work.get('uitFunded') else '', work.get('note', '')]
        for column, value in enumerate(values, start=1):
            sheet.cell(row=row, column=column, value=value)
    out = io.BytesIO()
    workbook.save(out)
    return out.getvalue(), len(order), sorted(missing)
