import copy
import pytest
from test_api import client
from monthly_report import compose, work_key, docx_bytes
from paper_identity import paper_key, same_work
from school_statistics import paper_catalog
from school_form import form_sections
from discussion_report import by_member
from test_monthly import paper, doc_text, scheduled

TITLE = 'DisenID: Identity-Preserving Disentangled Personalization for Multi-Subject Generation'
AUTHORS = 'Gia-Nghia Tran, Quang-Huy Che, Trong-Tai Dam Vu, Bich-Nga Pham, Vinh-Tiep Nguyen, Trung-Nghia Le, Minh-Triet Tran'


def pair():
    one = paper(id='nghia', title=TITLE, date='2026-07-21', venue='Neurocomputing',
                ranking='Q1', index='ISI', status='Chưa rõ', memberId=9, memberIds=[9,7,10,11,1],
                role='First author', authors=AUTHORS)
    two = {**one, 'id':'tiep', 'memberId':1, 'role':'Co-author', 'venue':'Neurocomputing2026',
           'authors':AUTHORS.replace('Trung-Nghia Le,', 'Trung-Nghia Le ,')}
    return one, two


@pytest.mark.parametrize('venue', ['Neurocomputing2026', 'Neurocomputing 2026', 'Neurocomputing (2026)', 'Neurocomputing-2026'])
def test_journal_reporting_year_matches(venue):
    expected = paper_key(TITLE, 'Neurocomputing')
    assert paper_key(TITLE, venue) == expected
    assert same_work({'type': 'Paper', 'title': TITLE, 'venue': venue}, 'Paper', TITLE, 'Neurocomputing')


def test_conference_editions_and_other_venues_or_titles_are_not_collapsed():
    assert paper_key(TITLE, 'MAPR2026') == paper_key(TITLE, 'MAPR 2026')
    assert paper_key(TITLE, 'MAPR2026') != paper_key(TITLE, 'MAPR2027')
    assert paper_key(TITLE, 'NCAA2026') != paper_key(TITLE, 'Neurocomputing2026')
    assert paper_key(TITLE+' Extended Version', 'Neurocomputing') != paper_key(TITLE, 'Neurocomputing')
    assert paper_key(TITLE, 'UnknownJournal2026') != paper_key(TITLE, 'UnknownJournal')
    assert paper_key(TITLE, 'Journal12026') != paper_key(TITLE, 'Journal1')


def test_disenid_counts_once_keeps_members_roles_and_unknown_status():
    records = list(pair()); original = copy.deepcopy(records)
    assert work_key(records[0]) == work_key(records[1])
    report = compose(records, '2026-07')
    assert report['works'] == 1 and report['records'] == 2
    metrics = report['schoolSummary']['metrics']['paper']
    assert metrics['journal'] == metrics['isiOnly'] == metrics['works'] == 1
    assert metrics['scopus'] == metrics['conference'] == 0
    assert report['counts']['acceptedJournal'] == 0
    assert report['sections']['a1'].count(TITLE) == 1
    assert '01 bài báo tạp chí ISI Q1' in form_sections(report)['a1']
    school = doc_text(docx_bytes(report, 'school'))
    assert school.count('01 bài báo tạp chí ISI Q1') == 2  # A1 is copied to A2.
    discussion = {m['id']:m for m in by_member(report)}
    for member in (9,7,10,11,1):
        assert len([line for line in discussion[member]['done'] if TITLE in line]) == 1
    assert records == original


def test_editable_school_body_deduplicates_even_when_both_lines_remain():
    rows = [f"{r['title']} — {r['venue']}; {r['ranking']}; {r['index']} (Nguyễn Vinh Tiệp)" for r in pair()]
    catalog = paper_catalog(rows, [])
    assert catalog['works'] == catalog['journal'] == catalog['isiOnly'] == 1


def test_journal_display_is_canonical_even_when_year_suffixed_record_is_first():
    from paper_identity import canonical_venue
    from school_statistics import prior_papers
    records = list(pair())
    records[0]['venue'] = 'Neurocomputing2026'
    before = copy.deepcopy(records)
    report = compose(records, '2026-07')
    assert ' — Neurocomputing; Q1; ISI' in report['sections']['a1']
    assert 'Neurocomputing2026' not in report['sections']['a1']
    assert all('Neurocomputing2026' not in line for line in prior_papers(records, '2026-08'))
    assert 'Neurocomputing2026' not in doc_text(docx_bytes(report, 'discussion'))
    assert canonical_venue('MAPR2026') == 'MAPR2026'
    assert canonical_venue('Unknown Journal2026') == 'Unknown Journal2026'
    assert records == before


def test_existing_draft_reconciles_without_manual_regeneration(scheduled, monkeypatch):
    import monthly_report
    import monthly_assembly
    import monthly_service
    import store
    with store.mutation() as conn:
        for row in pair():
            conn.execute(store.insert(store.reports).values(id=row['id'], mailbox=store.mailbox(), payload=row))
    with monkeypatch.context() as old_code:
        old_code.setattr(monthly_report, 'work_key', lambda r:(r['type'],r['title'],r['venue']))
        old_code.setattr(monthly_assembly, 'canonical_venue', lambda venue: venue)
        previous = monthly_service.read_draft('2026-07')
    assert previous['sections']['a1'].count(TITLE) == 2
    current = monthly_service.read_draft('2026-07')
    assert current['sections']['a1'].count(TITLE) == 1
    assert current['revision'] == previous['revision'] + 1
    assert monthly_service.read_draft('2026-07')['revision'] == current['revision']
