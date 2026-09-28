import copy
import io
from docx import Document
from sqlalchemy import select
from monthly_layout import paired_report, LAYOUT
from monthly_report import compose, docx_bytes
from school_form import form_sections
import monthly_service as service
from test_monthly import paper, scheduled, client, doc_text
from test_api import login


def bodies(blob):
    result = {}; key = None
    for p in Document(io.BytesIO(blob)).paragraphs:
        if p.style.name == 'Heading 1':
            key = p.text.split(':')[0];result[key] = []
        elif key and p.text.startswith('• '):
            result[key].append(p.text)
    return result


def test_mirrored_output_without_doubling_source_counts_or_status_labels():
    rows=[paper(status='Accepted'),paper(id='two',title='Another scientific article',status='Chưa rõ')]
    r=compose(rows,'2026-09')
    assert r['works']==2 and r['counts']['acceptedConference']==1
    assert r['sections']['a1']==r['sections']['a2']
    assert r['sections']['a1'].count('A study of realistic video retrieval')==1
    school=form_sections(r)
    assert school['a1']==school['a2']
    assert school['b1']==school['b2']
    for variant in ('school','discussion'):
        text=doc_text(docx_bytes(r,variant))
        for label in ('Accepted','chưa rõ trạng thái','Chưa xác nhận'):
            assert label not in text
    assert 'Được chấp nhận 02 bài báo hội nghị' in doc_text(docx_bytes(r,'school'))
    assert len(bodies(docx_bytes(r,'discussion')))==12
    assert rows[0]['status']=='Accepted' and rows[1]['status']=='Chưa rõ'


def test_legacy_draft_merge_preserves_unique_tasks_and_no_duplicate_headings():
    r=compose([],'2026-09');r.pop('layoutVersion')
    r['sections'].update(a1='Công bố khoa học:\nĐược chấp nhận 1 bài báo hội nghị.\nĐược chấp nhận: Paper Alpha (Thìn)',
        a2='Công bố khoa học:\nĐược chấp nhận: Paper Alpha (Thìn)\nAccepted: Paper Beta (Huy)',
        aOther='Công bố khoa học:\nBài báo chưa rõ trạng thái: Paper Gamma (Tiệp)',
        b1='Dự định một',b2='Dự định hai',bOther='Dự định ba',recommendations='Kiến nghị cũ')
    original=copy.deepcopy(r)
    converted=paired_report(r)
    a=converted['sections']['a1']
    assert converted['sections']['a2']==a and a.count('Công bố khoa học:')==1
    assert all(a.count(s)==1 for s in ('Paper Alpha','Paper Beta','Paper Gamma'))
    assert converted['sections']['b1']==converted['sections']['b2']=='Dự định một\nDự định hai\nDự định ba'
    assert converted['sections']['recommendations']=='Kiến nghị cũ'
    assert paired_report(converted)==converted and r==original
    converted['sections']['a1']=''
    assert paired_report(converted)['sections']['a2']==''


def test_two_field_api_save_download_and_scheduled_attachments(scheduled):
    c=scheduled;login(c);r=c.get('/api/monthly/2026-09').json()
    payload={k:r[k] for k in ('revision','strategyLabel','signatory')}
    payload['sections']={'a1':'KPI bài báo: hoàn thành 02 bài báo Scopus','b1':'01 NCS sẽ báo cáo chuyên đề 3'}
    response=c.put('/api/monthly/2026-09',json=payload,headers={'Origin':'http://testserver'})
    assert response.status_code==200,response.text
    sections=response.json()['sections']
    assert sections['a1']==sections['a2']==payload['sections']['a1']
    assert sections['b1']==sections['b2']==payload['sections']['b1']
    assert c.put('/api/monthly/2026-09',json=payload,headers={'Origin':'http://testserver'}).status_code==409
    text=doc_text(c.get('/api/monthly/2026-09/school.docx').content)
    assert 'Được chấp nhận' not in text and '…' not in text
    assert text.count('01 NCS sẽ nhập học/ báo cáo CĐ 1')==2
    from datetime import datetime
    from monthly_report import VN
    import base64, store
    assert service.enqueue_due(datetime(2026,9,28,9,tzinfo=VN))
    with store.engine.connect() as conn:
        outgoing=conn.execute(select(service.batches.c.payload)).scalar_one()
    text=doc_text(base64.b64decode(outgoing['attachments'][1]['content']))
    assert 'Được chấp nhận' not in text and '…' not in text
    assert text.count('01 NCS sẽ nhập học/ báo cáo CĐ 1')==2
    # Clearing A must also clear its mirrored A.2, not restore an earlier copy.
    payload.update(revision=response.json()['revision'],sections={'a1':'','b1':'Kế hoạch mới'})
    cleared=c.put('/api/monthly/2026-09',json=payload,headers={'Origin':'http://testserver'}).json()
    assert cleared['sections']['a1']==cleared['sections']['a2']==''
