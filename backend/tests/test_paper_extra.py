"""The extra paper fields the school's workbook asks for, the Crossref lookup and the export. Nothing here touches the
network: every lookup gets a fake fetch."""
import io
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote
import pytest
import requests
from openpyxl import load_workbook
from test_api import client, login
from test_member_accounts import ORIGIN, seed, sign_in
from test_admin_reports import edit_payload
from test_monthly import paper
import member_policy
import paper_extra
import store

VN = timezone(timedelta(hours=7))
# OpenAlex's answer for a CVPR paper: no DOI, only the open-access page.
OPENALEX_CVF = {'doi': None, 'title': 'A second paper by Huy about retrieval', 'publication_date': '2026-06-17', 'type': 'article',
                'biblio': {'volume': None, 'issue': None, 'first_page': '1200', 'last_page': '1210'},
                'primary_location': {'landing_page_url': 'https://openaccess.thecvf.com/content/CVPR2026/html/huy.html',
                                     'pdf_url': 'https://openaccess.thecvf.com/content/CVPR2026/papers/huy.pdf',
                                     'source': {'display_name': 'CVPR 2026'}}}
RECORD = {'DOI': '10.1109/TIP.2026.123', 'title': ['A study of realistic video retrieval'],
          'container-title': ['IEEE Transactions on Image Processing'], 'volume': '35', 'issue': '2', 'page': '100-110',
          'published-print': {'date-parts': [[2026, 3, 15]]}, 'type': 'journal-article', 'publisher': 'IEEE'}


@pytest.fixture(autouse=True)
def clean_codes():
    member_policy.reset_cache()
    yield
    with store.engine.begin() as conn:
        conn.execute(store.workflow_settings.delete().where(store.workflow_settings.c.key.in_(['member_codes', 'doi_lookup_at'])))
    member_policy.reset_cache()


def http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(response=response)


def test_a_doi_is_recognised_in_the_forms_people_paste_it():
    assert paper_extra.clean_doi('https://doi.org/10.1109/TIP.2026.123') == '10.1109/TIP.2026.123'
    assert paper_extra.clean_doi('doi: 10.1109/TIP.2026.123.') == '10.1109/TIP.2026.123'
    assert paper_extra.clean_doi('  ') == ''
    with pytest.raises(ValueError):
        paper_extra.clean_doi('TIP.2026.123')


def test_a_crossref_record_becomes_the_apps_fields():
    found = paper_extra.details(RECORD)
    assert found == {'doi': '10.1109/TIP.2026.123', 'title': 'A study of realistic video retrieval',
                     'venue': 'IEEE Transactions on Image Processing', 'volume': 'Vol. 35, No. 2, pp. 100-110',
                     'publishedOn': '2026-03-15', 'kind': 'journal-article', 'publisher': 'IEEE',
                     'link': '', 'pdfUrl': '', 'source': 'Crossref'}
    assert paper_extra._date_of({'issued': {'date-parts': [[2026]]}}) == ''
    assert paper_extra._date_of({'issued': {'date-parts': [[2026, 4]]}}) == '2026-04-01'


def test_a_doi_is_read_through_doi_org_whatever_registry_issued_it():
    asked = []
    # doi.org answers in CSL: a flat record, the title a plain string. This one is an arXiv DOI, registered at DataCite.
    csl = {'DOI': '10.48550/arxiv.2601.01234', 'title': 'A study of realistic video retrieval', 'publisher': 'arXiv',
           'issued': {'date-parts': [[2026, 1, 5]]}, 'type': 'article'}
    def fetch(url):
        asked.append(url)
        return csl
    found = paper_extra.lookup('10.48550/arXiv.2601.01234', fetch=fetch)
    assert asked == ['https://doi.org/10.48550/arXiv.2601.01234']
    assert found['doi'] == '10.48550/arxiv.2601.01234' and found['publishedOn'] == '2026-01-05' and found['source'] == 'doi.org'
    assert paper_extra.lookup('10.1109/none', fetch=lambda url: (_ for _ in ()).throw(http_error(404))) is None
    with pytest.raises(requests.HTTPError):
        paper_extra.lookup('10.1109/none', fetch=lambda url: (_ for _ in ()).throw(http_error(503)))


def network(crossref=(), openalex=(), fail=()):
    """A fake internet: Crossref and OpenAlex answer with these records; a service named in fail is down."""
    asked = []
    def fetch(url):
        service = 'crossref' if 'crossref' in url else 'openalex' if 'openalex' in url else 'other'
        asked.append(service)
        if service in fail:
            raise requests.ConnectionError()
        if service == 'crossref':
            return {'message': {'items': list(crossref)}}
        return {'results': list(openalex)}
    return fetch, asked


def test_a_title_search_trusts_only_the_same_title():
    longer = {**RECORD, 'title': ['A study of realistic video retrieval and more things besides']}
    fetch, asked = network(crossref=[longer, RECORD])
    assert paper_extra.search('A study of realistic video retrieval', fetch=fetch)['doi'] == '10.1109/TIP.2026.123'
    assert asked == ['crossref']
    fetch, asked = network(crossref=[{**RECORD, 'title': ['A survey of video retrieval benchmarks']}])
    assert paper_extra.search('A study of realistic video retrieval', fetch=fetch) is None
    assert asked == ['crossref', 'openalex']
    assert not paper_extra.same_title('Short title', 'Short title')   # too short to be sure


def test_openalex_answers_what_crossref_does_not_know():
    fetch, asked = network(openalex=[OPENALEX_CVF])
    found = paper_extra.search('A second paper by Huy about retrieval', fetch=fetch)
    assert asked == ['crossref', 'openalex']
    assert found['doi'] == '' and found['link'] == 'https://openaccess.thecvf.com/content/CVPR2026/html/huy.html'
    assert found['volume'] == 'pp. 1200-1210' and found['venue'] == 'CVPR 2026' and found['source'] == 'OpenAlex'
    with_doi = {**OPENALEX_CVF, 'doi': 'https://doi.org/10.1109/CVPR.2026.42'}
    found = paper_extra.search('A second paper by Huy about retrieval', fetch=network(openalex=[with_doi])[0])
    assert found['doi'] == '10.1109/CVPR.2026.42' and found['link'] == ''
    # Crossref down: OpenAlex still answers. Both down: the caller hears about it.
    assert paper_extra.search('A second paper by Huy about retrieval', fetch=network(openalex=[OPENALEX_CVF], fail=['crossref'])[0])
    with pytest.raises(requests.ConnectionError):
        paper_extra.search('A second paper by Huy about retrieval', fetch=network(fail=['crossref', 'openalex'])[0])


def test_the_daily_lookup_runs_once_a_day_and_marks_what_it_found(client):
    seed()
    with store.mutation() as conn:
        old = paper(id='old-paper', date='2019-01-01', title='An old paper nobody needs a DOI for anymore')
        conn.execute(store.insert(store.reports).values(id='old-paper', mailbox=store.mailbox(), payload=old))
    fetch, asked = network(crossref=[RECORD])
    now = datetime(2026, 12, 17, 9, tzinfo=VN)
    assert paper_extra.auto_lookup(now=now, fetch=fetch) == 1
    assert asked == ['crossref', 'crossref', 'openalex']   # thin-paper found at once; huy-paper also asked OpenAlex
    with store.engine.connect() as conn:
        rows = {r['id']: r for r in conn.execute(store.select(store.reports.c.payload)).scalars()}
    assert rows['thin-paper']['doi'] == '10.1109/TIP.2026.123' and rows['thin-paper']['doiSource'] == 'auto'
    assert rows['thin-paper']['foundBy'] == 'Crossref'
    assert rows['thin-paper']['volume'] == 'Vol. 35, No. 2, pp. 100-110' and rows['thin-paper']['publishedOn'] == '2026-03-15'
    assert rows['thin-paper']['venue'] == 'MAPR 2026'            # a venue already written is kept
    assert 'doi' not in rows['huy-paper'] and rows['huy-paper']['doiLookupAt']
    assert 'doiLookupAt' not in rows['old-paper']
    assert paper_extra.auto_lookup(now=now + timedelta(hours=3), fetch=fetch) == 0 and len(asked) == 3
    assert paper_extra.auto_lookup(now=now + timedelta(days=1), fetch=fetch) == 0 and len(asked) == 3   # huy waits a month
    assert paper_extra.auto_lookup(now=now + timedelta(days=32), fetch=fetch) == 0 and len(asked) == 5


def test_a_paper_without_a_doi_gets_its_page_and_is_asked_again_later(client):
    seed()
    with store.mutation() as conn:
        huy = paper(id='huy-paper', memberId=7, memberIds=[7], title='A second paper by Huy about retrieval', authors='Huy Che')
        conn.execute(store.update(store.reports).where(store.reports.c.id == 'huy-paper').values(payload=huy))
    fetch, asked = network(openalex=[OPENALEX_CVF])
    now = datetime(2026, 12, 17, 9, tzinfo=VN)
    assert paper_extra.auto_lookup(now=now, fetch=fetch) == 1
    with store.engine.connect() as conn:
        row = conn.execute(store.select(store.reports.c.payload).where(store.reports.c.id == 'huy-paper')).scalar_one()
    assert row['refUrl'] == 'https://openaccess.thecvf.com/content/CVPR2026/html/huy.html' and row['refSource'] == 'auto'
    assert row['pdfUrl'].endswith('huy.pdf') and row['foundBy'] == 'OpenAlex' and 'doi' not in row
    count = len(asked)
    paper_extra.auto_lookup(now=now + timedelta(days=40), fetch=fetch)
    assert asked.count('openalex') == asked[:count].count('openalex') + 1   # thin-paper again, not huy (linked: 90 days)
    paper_extra.auto_lookup(now=now + timedelta(days=95), fetch=fetch)
    # On the export the page stands in for the DOI link.
    login(client)
    sheet = load_workbook(io.BytesIO(client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['huy-paper']}).content))['Bài báo']
    assert sheet['F2'].value == 'https://openaccess.thecvf.com/content/CVPR2026/html/huy.html'


def test_a_failing_lookup_leaves_the_paper_for_next_time(client):
    seed()
    fetch, _ = network(fail=['crossref', 'openalex'])
    assert paper_extra.auto_lookup(now=datetime(2026, 12, 17, tzinfo=VN), fetch=fetch) == 0
    with store.engine.connect() as conn:
        row = conn.execute(store.select(store.reports.c.payload).where(store.reports.c.id == 'thin-paper')).scalar_one()
    assert 'doi' not in row and row['doiLookupAt']


def test_an_admin_saves_the_extra_fields_and_they_follow_the_type(client):
    rows = seed()
    login(client)
    extras = {'doi': 'https://doi.org/10.1109/TIP.2026.123', 'publishedOn': '2026-03-15', 'volume': 'Vol. 35',
              'pdfUrl': 'https://example.org/paper.pdf', 'titleVi': 'Một nghiên cứu', 'uitFunded': True, 'note': 'ghi chú'}
    saved = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(rows[0], **extras))
    assert saved.status_code == 200, saved.text
    report = saved.json()['report']
    assert report['doi'] == '10.1109/TIP.2026.123' and report['doiSource'] == 'manual' and report['uitFunded'] is True
    assert report['titleVi'] == 'Một nghiên cứu' and report['publishedOn'] == '2026-03-15'
    bad = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(report, doi='not-a-doi'))
    assert bad.status_code == 422
    bad = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(report, publishedOn='15/03/2026'))
    assert bad.status_code == 422
    # Turned into a seminar, the paper-only fields go away; the DOI cleared by hand forgets its source.
    seminar = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(report, type='Seminar', memberIds=[2]))
    assert seminar.status_code == 200, seminar.text
    assert not any(key in seminar.json()['report'] for key in ('doi', 'doiSource', 'titleVi', 'uitFunded'))


def test_a_person_who_saves_an_auto_found_doi_has_checked_it(client):
    rows = seed()
    login(client)
    with store.mutation() as conn:
        found = {**rows[0], 'doi': '10.1109/TIP.2026.123', 'doiSource': 'auto', 'doiFoundAt': store.now()}
        conn.execute(store.update(store.reports).where(store.reports.c.id == 'thin-paper').values(payload=found))
    # The payload names no DOI, as an older page would: the stored one is kept and now counts as seen.
    saved = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(found, venue='MAPR 2026 (updated)'))
    assert saved.json()['report']['doi'] == '10.1109/TIP.2026.123' and saved.json()['report']['doiSource'] == 'checked'
    cleared = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(saved.json()['report'], doi=''))
    assert 'doiSource' not in cleared.json()['report'] and cleared.json()['report']['doi'] == ''
    # The page link found for a paper without DOI follows the same rule.
    with store.mutation() as conn:
        linked = {**cleared.json()['report'], 'refUrl': 'https://openaccess.thecvf.com/x.html', 'refSource': 'auto'}
        conn.execute(store.update(store.reports).where(store.reports.c.id == 'thin-paper').values(payload=linked))
    seen = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(linked))
    assert seen.json()['report']['refSource'] == 'checked'
    typed = client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(seen.json()['report'], refUrl='https://example.org/p'))
    assert typed.json()['report']['refSource'] == 'manual'
    assert client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(typed.json()['report'], refUrl='ftp://x')).status_code == 422


def test_a_member_adds_the_doi_of_their_own_paper_only(client):
    seed()
    sign_in(client, 'thindv')
    mine = client.put('/api/reports/thin-paper/mine', headers=ORIGIN, json={'revision': 0, 'doi': 'doi:10.1109/TIP.2026.123', 'uitFunded': True})
    assert mine.status_code == 200, mine.text
    assert mine.json()['report']['doi'] == '10.1109/TIP.2026.123' and mine.json()['report']['doiSource'] == 'manual'
    assert mine.json()['report']['uitFunded'] is True
    assert client.put('/api/reports/thin-paper/mine', headers=ORIGIN, json={'revision': 1, 'doi': 'nope'}).status_code == 422
    assert client.put('/api/reports/huy-paper/mine', headers=ORIGIN, json={'revision': 0, 'doi': '10.1/x'}).status_code == 403
    assert client.put('/api/reports/thin-month/mine', headers=ORIGIN, json={'revision': 0, 'doi': '10.1/x'}).status_code == 422


def test_the_doi_endpoint_answers_from_crossref(client, monkeypatch):
    seed()
    sign_in(client, 'thindv')
    monkeypatch.setattr(paper_extra, 'fetch_json', lambda url: {'message': RECORD})
    found = client.get('/api/doi', params={'doi': 'https://doi.org/10.1109/TIP.2026.123'})
    assert found.status_code == 200 and found.json()['volume'] == 'Vol. 35, No. 2, pp. 100-110'
    assert client.get('/api/doi', params={'doi': 'junk'}).status_code == 422
    monkeypatch.setattr(paper_extra, 'fetch_json', lambda url: (_ for _ in ()).throw(http_error(404)))
    assert client.get('/api/doi', params={'doi': '10.1109/none'}).status_code == 404
    monkeypatch.setattr(paper_extra, 'fetch_json', lambda url: (_ for _ in ()).throw(requests.ConnectionError()))
    assert client.get('/api/doi', params={'doi': '10.1109/none'}).status_code == 502
    client.post('/api/logout', headers=ORIGIN)
    assert client.get('/api/doi', params={'doi': '10.1109/none'}).status_code == 401


def test_admins_give_members_the_codes_the_school_wants(client):
    login(client)
    saved = client.put('/api/members/2/code', headers=ORIGIN, json={'code': 'GV0123', 'student': False})
    assert saved.status_code == 200, saved.text
    assert saved.json()['code'] == 'GV0123' and saved.json()['student'] is False
    assert client.put('/api/members/7/code', headers=ORIGIN, json={'code': '23560056', 'student': True}).json()['student'] is True
    listed = {m['id']: m for m in client.get('/api/members').json()['members']}
    assert listed[2]['code'] == 'GV0123' and listed[7]['code'] == '23560056' and listed[1]['code'] == ''
    assert client.put('/api/members/2/code', headers=ORIGIN, json={'code': 'has space', 'student': False}).status_code == 422
    assert client.put('/api/members/2/code', headers=ORIGIN, json={'code': '', 'student': False}).json()['code'] == ''
    assert client.put('/api/members/999/code', headers=ORIGIN, json={'code': 'X', 'student': False}).status_code == 404
    client.post('/api/logout', headers=ORIGIN)
    sign_in(client, 'thindv')
    assert client.put('/api/members/2/code', headers=ORIGIN, json={'code': 'GV1', 'student': False}).status_code == 403


def test_the_export_fills_the_schools_workbook_column_for_column(client):
    rows = seed()
    login(client)
    client.put('/api/members/2/code', headers=ORIGIN, json={'code': 'GV0123', 'student': False})
    client.put('/api/members/7/code', headers=ORIGIN, json={'code': '23560056', 'student': True})
    client.put('/api/reports/thin-paper', headers=ORIGIN, json=edit_payload(
        rows[0], doi='10.1109/TIP.2026.123', publishedOn='2026-03-15', volume='Vol. 35', titleVi='Một nghiên cứu', uitFunded=True, note='ghi chú'))
    with store.mutation() as conn:
        # Huy reported the same paper from his side: one row, both codes.
        twin = paper(id='thin-paper-huy', memberId=7, memberIds=[7, 2], authors='Dang Thin, Huy Che', pdfUrl='https://example.org/p.pdf')
        conn.execute(store.insert(store.reports).values(id='thin-paper-huy', mailbox=store.mailbox(), payload=twin))
    response = client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['thin-paper', 'thin-paper-huy', 'huy-paper', 'thin-month'], 'label': 'thang 12-2026'})
    assert response.status_code == 200, response.text
    assert response.headers['content-disposition'] == 'attachment; filename="bai-bao-thang-12-2026.xlsx"'
    assert response.headers['x-row-count'] == '2' and unquote(response.headers['x-missing-codes']) == ''
    sheet = load_workbook(io.BytesIO(response.content))['Bài báo']
    header = [cell.value for cell in sheet[1]]
    assert header[0] == 'Tên tiếng Anh (*)' and header[7] == 'Tác giả GV (magv) (*)' and header[15] == 'Thông tin khác'
    first = [cell.value for cell in sheet[2]]
    assert first == ['A study of realistic video retrieval', '2026-09-03', '2026-03-15', 'MAPR 2026', 'Vol. 35',
                     'https://doi.org/10.1109/TIP.2026.123', 'https://example.org/p.pdf', 'GV0123', '23560056',
                     'Dang Thin, Huy Che', 'Một nghiên cứu',
                     'Công nghệ Thông tin & Truyền thông (gồm: Công nghệ thông tin, Điện - Điện tử - Vi Mạch)', 'PTNMMLAB',
                     None, 'x', 'ghi chú']
    second = [cell.value for cell in sheet[3]]
    assert second[0] == 'A second paper by Huy' and second[5] is None and second[7] is None and second[8] == '23560056'
    assert sheet.max_row == 3


def test_the_export_names_members_without_a_code_and_follows_the_settings(client):
    seed()
    login(client)
    client.put('/api/config', headers=ORIGIN, json={'values': {'EXPORT_GROUP': 'B2DL'}})
    response = client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['thin-paper']})
    assert response.status_code == 200
    assert unquote(response.headers['x-missing-codes']) == 'Che Huy; Dang Thin' or set(unquote(response.headers['x-missing-codes']).split('; ')) == {
        next(m['name'] for m in member_policy.DIRECTORY if m['id'] == 2), next(m['name'] for m in member_policy.DIRECTORY if m['id'] == 7)}
    sheet = load_workbook(io.BytesIO(response.content))['Bài báo']
    assert sheet['M2'].value == 'B2DL' and sheet['H2'].value is None
    assert client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['thin-month']}).status_code == 422
    client.post('/api/logout', headers=ORIGIN)
    sign_in(client, 'thindv')
    assert client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['thin-paper']}).status_code == 200
    client.post('/api/logout', headers=ORIGIN)
    assert client.post('/api/papers/export', headers=ORIGIN, json={'ids': ['thin-paper']}).status_code == 401


def test_a_csv_with_a_doi_column_keeps_it(client):
    import bulk_import
    text = 'Loại,Ngày,Tên,Người phụ trách,Tác giả,Nơi công bố,Trạng thái,Vai trò,Index,Ranking,DOI\n' \
           'Paper,2026-10-01,A brand new paper about retrieval,Huy Che,Huy Che,ICCV 2026,Accepted,First author,Scopus,A,https://doi.org/10.1000/abc\n'
    result = bulk_import.add(text, 'Paper', 'admin')
    assert result['added'] == 1
    records, _ = store.read_reports()
    added = next(r for r in records if r['title'] == 'A brand new paper about retrieval')
    assert added['doi'] == '10.1000/abc' and added['doiSource'] == 'manual'
    page = text.replace('A brand new paper about retrieval', 'Another new paper about retrieval').replace(
        'https://doi.org/10.1000/abc', 'https://openaccess.thecvf.com/p.html').replace('ICCV 2026', 'CVPR 2026')
    assert bulk_import.add(page, 'Paper', 'admin')['added'] == 1
    records, _ = store.read_reports()
    added = next(r for r in records if r['title'] == 'Another new paper about retrieval')
    assert added['refUrl'] == 'https://openaccess.thecvf.com/p.html' and 'doi' not in added


def test_a_mailbox_rescan_keeps_what_the_lookup_found(client):
    """The worker reads Gmail every minute and rebuilds each unedited report from its mail. A DOI the daily lookup
    found (and the mark that it searched) must not vanish with the next rescan."""
    import copy
    from models import Bundle
    from test_api import bundle
    original = Bundle.model_validate(bundle())
    store.ingest(copy.deepcopy(original))
    report = store.read_reports()[0][0]
    assert report['type'] == 'Paper' and not report.get('adminEditedAt')
    with store.mutation() as conn:
        found = {**report, 'doi': '10.1109/TIP.2026.123', 'doiSource': 'auto', 'foundBy': 'Crossref',
                 'volume': 'Vol. 35', 'doiLookupAt': '2026-12-18T09:00:00+07:00'}
        conn.execute(store.update(store.reports).where(store.reports.c.id == report['id']).values(payload=found))
    store.ingest(copy.deepcopy(original))
    again = store.read_reports()[0][0]
    assert again['doi'] == '10.1109/TIP.2026.123' and again['doiSource'] == 'auto' and again['foundBy'] == 'Crossref'
    assert again['volume'] == 'Vol. 35' and again['doiLookupAt'] == '2026-12-18T09:00:00+07:00'


def test_an_arxiv_doi_found_by_the_lookup_is_only_a_link():
    found = {'doi': '10.48550/arxiv.2611.09200', 'link': '', 'source': 'OpenAlex', 'venue': 'arXiv'}
    changes = paper_extra.filled({'venue': 'ICCV 2027'}, found, 'auto')
    assert 'doi' not in changes and changes['refUrl'] == 'https://arxiv.org/abs/2611.09200'
    assert changes['refSource'] == 'auto' and 'venue' not in changes
