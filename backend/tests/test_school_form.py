"""School totals use all declared works; absent metrics are omitted."""
import copy
import re
from monthly_report import compose, docx_bytes
from school_form import form_sections
from test_monthly import paper, doc_text


def test_empty_metrics_are_omitted_but_required_sections_remain():
    report = compose([], '2026-09')
    form = form_sections(report)
    assert form == dict.fromkeys(('a1', 'a2', 'b1', 'b2'), '')
    text = doc_text(docx_bytes(report, 'school'))
    assert 'Phần A. 1:' in text and 'Phần A. 2:' in text
    assert 'Phần B. 1:' in text and 'Phần B. 2:' in text
    for absent in ('Phần 3:', 'Được chấp nhận', 'Sẽ nộp', '…', 'Chưa có nội dung', 'Mã đơn vị: 6'):
        assert absent not in text


def test_july_32_works_even_when_only_two_have_accepted_status():
    ranks = ['A*'] + ['A']*2 + ['B']*2 + ['C'] + ['C-Unranked']*26
    rows = [paper(id=str(i), title=f'July research paper {i}', date='2026-07-15', ranking=rank,
                  status='Accepted' if i < 2 else 'Chưa rõ') for i, rank in enumerate(ranks)]
    rows += [paper(id='copy', title=rows[0]['title'], date='2026-07-15', ranking='A*', memberIds=[1]),
             paper(id='other-month', title='August work', date='2026-08-01'),
             paper(id='outside', title='Outside lab', date='2026-07-15', memberIds=[]),
             paper(id='deleted', title='Removed work', date='2026-07-15', deletedAt='2026-07-20')]
    report = compose(rows, '2026-07')
    assert report['counts']['acceptedConference'] == 2  # Reproduces the former bug.
    original = copy.deepcopy(report)
    form = form_sections(report)
    assert form['a1'] == form['a2']
    counts = re.findall(r'Được chấp nhận (\d+) bài báo hội nghị[^\n]*? (A\*|A|B|C|Scopus)$', form['a1'], re.M)
    assert counts == [('01', 'A*'), ('02', 'A'), ('02', 'B'), ('01', 'C'), ('26', 'Scopus')]
    assert sum(int(n) for n, _ in counts) == 32
    assert form['b1'] == form['b2'] == ''
    document = doc_text(docx_bytes(report, 'school'))
    assert all(document.count(line) == 2 for line in form['a1'].splitlines())
    assert 'C-Unranked' not in document
    assert 'C-Unranked' in doc_text(docx_bytes(report, 'discussion'))
    assert 'Được chấp nhận 02 bài báo hội nghị.' not in document
    assert '…' not in document and 'Sẽ nộp' not in document and 'Hoàn tất nghiệm thu' not in document
    assert report == original and rows[3]['status'] == 'Chưa rõ'


def test_monthly_scope_journals_isi_missing_index_and_stale_counters():
    rows = [paper(id='q1', title='Journal study', ranking='Q1', index='ISI'),
            paper(id='c', title='Conference study', ranking='C-Unranked', index=None),
            paper(id='old', title='Earlier study', ranking='Q2', date='2026-08-10')]
    report = compose(rows, '2026-09')
    report.update(paperScope='year', counts={'acceptedConference':500, 'acceptedJournal':700})
    form = form_sections(report)
    assert 'Được chấp nhận 01 bài báo tạp chí ISI Q1' in form['a1']
    assert 'Được chấp nhận 01 bài báo hội nghị rank Scopus' in form['a1']
    assert 'Q2' not in form['a1'] and '500' not in form['a1'] and '700' not in form['a1']
    report['sections']['a1']=''
    assert form_sections(report)['a1'] == ''


def test_declared_tasks_fill_only_relevant_slots_and_preview_matches_docx():
    tasks = paper(id='tasks', type='Báo cáo tháng', monthlyTasksVersion=2,
                  monthlyTasks={'done': [{'date': '', 'content': 'Nộp 02 bài báo tạp chí Q1'},
                                         {'date': '', 'content': 'Nghiệm thu 2 đề tài D1'},
                                         {'date': '', 'content': '01 NCS đã báo cáo xong chuyên đề 3'}],
                                'planned': ['Nộp 03 bài báo hội nghị', 'Đăng ký 01 đề tài NAFOSTED']})
    report = compose([tasks], '2026-09')
    form = form_sections(report)
    assert 'Đã nộp 02 bài báo tạp chí' in form['a1']
    assert 'Được chấp nhận' not in form['a1']
    assert 'Hoàn tất nghiệm thu 02 đề tài' in form['a1']
    assert '01 NCS đã hoàn thành' in form['a1']
    assert 'Sẽ nộp 03 bài báo hội nghị' in form['b1']
    assert 'Sẽ đăng ký 01 đề tài' in form['b1']
    assert 'Hoàn tất đăng ký' not in form['a1'] and 'Sẽ nghiệm thu' not in form['b1']
    document = doc_text(docx_bytes(report, 'school'))
    for line in set(form['a1'].splitlines() + form['b1'].splitlines()):
        expected = 4 if line in form['a1'].splitlines() and line in form['b1'].splitlines() else 2
        assert document.count(line) == expected
