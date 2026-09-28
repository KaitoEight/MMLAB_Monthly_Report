import io

from docx import Document
from test_api import client, login
from monthly_uploads import extract_tasks


def example_docx():
    doc = Document()
    for line in [
        'Phần A. 1: Kết quả tháng trước',
        'KPI bài báo: hoàn thành 02 bài báo Scopus.',
        'Hướng dẫn sinh viên nghiên cứu.',
        'Phần A. 2: Kết quả thường xuyên',
        'KPI bài báo: hoàn thành 02 bài báo Scopus.',
        'Phần B. 1: Kế hoạch tháng tới',
        'KPI NCS: chuẩn bị nộp 02 hồ sơ NCS.',
        'Phần B. 2: Kế hoạch thường xuyên',
        'KPI NCS: chuẩn bị nộp 02 hồ sơ NCS.',
    ]:
        doc.add_paragraph(line)
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()


def test_drop_docx_creates_month_draft_once_and_keeps_school_pairs(client):
    login(client)
    body = example_docx()
    headers = {'Origin': 'http://testserver', 'X-File-Name': 'bao-cao.docx'}
    first = client.post('/api/monthly/2026-09/upload', headers=headers, content=body)
    assert first.status_code == 200, first.text
    result = first.json()
    assert result['added'] and not result['duplicate']
    assert 'hoàn thành 02 bài' in result['done']
    assert result['done'].count('hoàn thành 02 bài') == 1
    assert result['planned'].count('chuẩn bị nộp') == 1
    report = client.get('/api/monthly/2026-09').json()
    assert report['sections']['a1'] == report['sections']['a2']
    assert report['sections']['b1'] == report['sections']['b2']
    assert report['sections']['a1'].count('hoàn thành 02 bài') == 1
    duplicate = client.post('/api/monthly/2026-09/upload', headers=headers, content=body)
    assert duplicate.json()['duplicate']
    assert client.get('/api/monthly/2026-09').json()['revision'] == report['revision']
    library = client.get('/api/monthly/uploads?period=2026-09').json()
    assert len(library) == 1 and library[0]['name'] == 'bao-cao.docx'
    original = client.get(f"/api/monthly/uploads/{result['id']}")
    assert original.content == body and original.headers['content-type'].startswith('application/vnd.openxmlformats')
    preview = client.get(f"/api/monthly/uploads/{result['id']}/preview").json()
    assert 'hoàn thành 02 bài' in preview['done']


def test_pdf_and_image_are_stored_without_claiming_monthly_tasks(client):
    login(client)
    headers = {'Origin': 'http://testserver', 'X-File-Name': 'preview.pdf'}
    pdf = client.post('/api/monthly/2026-11/upload', headers=headers, content=b'%PDF-1.4\n%%EOF')
    assert pdf.status_code == 200 and not pdf.json()['added']
    image = client.post('/api/monthly/2026-11/upload', headers={**headers, 'X-File-Name': 'figure.png'}, content=b'\x89PNG\r\n\x1a\nfigure')
    assert image.status_code == 200 and not image.json()['added']
    assert client.get('/api/monthly/2026-11').json()['revision'] == 0


def test_upload_rejects_unauthorized_oversized_and_disguised_files(client):
    body = example_docx()
    endpoint = '/api/monthly/2026-12/upload'
    headers = {'Origin': 'http://testserver', 'X-File-Name': 'task.docx'}
    assert client.post(endpoint, headers=headers, content=body).status_code == 401
    login(client)
    assert client.post(endpoint, headers={**headers, 'Origin': 'https://foreign.test'}, content=body).status_code == 403
    assert client.post(endpoint, headers=headers, content=b'not a Word file').status_code == 422
    assert client.post(endpoint, headers=headers, content=b'x' * (10 * 1024 * 1024 + 1)).status_code == 413
    assert client.get('/api/monthly/uploads').status_code == 200


def test_loose_done_planned_word_sections():
    document = Document()
    for value in ('Đã:', 'Thực hiện nghiên cứu NLP', 'Sẽ:', 'Chuẩn bị seminar CV'):
        document.add_paragraph(value)
    output = io.BytesIO()
    document.save(output)
    assert extract_tasks(output.getvalue()) == ('Thực hiện nghiên cứu NLP', 'Chuẩn bị seminar CV')
