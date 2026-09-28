from email.message import EmailMessage
from imap_fetch import analyze, needs_journal_recheck
from mmlab_pipeline.normalization import normalize_ranking


def test_forwarded_journal():
    m = EmailMessage()
    m['Subject'] = 'Fwd: NCAA-D-26-01467R2 - Editor Decision'
    m['From'] = 'Dang Thin <thindv@uit.edu.vn>'
    m.set_content('''Type of Report: Journal
Title of Work: Enhancing Cross-Lingual Target Aspect Sentiment Detection via Instruction-Tuned Small Language Models
All authors: Nguyen Xuan Phuc, Hao Duong Ngoc and Dang Thin, Nguyen Luu Thuy Ngan
Venue: NCAA
Role: Co author
Index: Scopus
Ranking: Q1 Scimago
''')
    e = analyze(m.as_bytes(), 'test-journal', '2026-09-24T10:59:00+07:00')
    r = e['report']
    assert e['state'] == 'reported'
    assert r['isValid'] is True
    assert (r['type'],r['ranking'],r['memberIds'],r['date'],r['role']) == ('Paper','Q1',[2],'2026-09-24','Co-author')


def test_explicit_rank_suffix_only():
    assert normalize_ranking('q2 (Scimago)') == 'Q2'
    for v in ['Q1/Q2 Scimago', 'not Q1 Scimago', 'Q5 Scimago']:
        assert normalize_ranking(v) == v


def test_cache_refresh_once():
    e = {'validation': {'data': {'report_type': 'Journal', 'ranking': 'Q1 Scimago'}}}
    assert needs_journal_recheck(e)
    e['journal_policy'] = 'journal-scimago-v1'
    assert not needs_journal_recheck(e)
    assert not needs_journal_recheck({'report': {'type': 'Paper', 'ranking': 'Q1'}})
