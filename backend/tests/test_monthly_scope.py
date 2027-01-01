from email.message import EmailMessage
from mmlab_pipeline.parser import parse_and_validate_email
from imap_fetch import analyze, MONTHLY_POLICY
from models import Report

SUBJECT = 'Fwd: Báo cáo tháng 9/2026'
SENDER = 'thindv@uit.edu.vn'
BODY = 'Đã:\n01/09, Huấn luyện mô hình\nSẽ:\nNộp bài'


def test_monthly_no_paper_metadata_required():
    result = parse_and_validate_email(SUBJECT, BODY, SENDER)
    assert result['is_valid']
    assert not result['missing_fields']
    assert not result['invalid_fields']


def test_monthly_ignores_supplied_paper_metadata():
    body = BODY + '\nRanking: XYZ\nRanking: OTHER\nIndex: nope\nRole: nope\nVenue:\nStatus: pending\nAccepted: no'
    result = parse_and_validate_email(SUBJECT, body, SENDER)
    assert result['is_valid'], result
    assert not result['needs_review']


def test_monthly_accepts_free_tasks_bad_dates_and_empty_plans():
    result = parse_and_validate_email(SUBJECT, 'Đã:\n32/09, Sai ngày\nSẽ:', SENDER)
    assert result['is_valid'],result
    assert result['data']['done'][0]['date']=='32/09'
    assert result['data']['planned']==[]
    result = parse_and_validate_email(SUBJECT, 'Đã:\n01/09, Xong việc', SENDER)
    assert result['is_valid']
    assert result['data']['planned'] is None


def test_absent_done_is_null_and_free_text_is_preserved():
    result=parse_and_validate_email(SUBJECT,'Sẽ:\nTìm hiểu mô hình',SENDER)
    assert result['is_valid']
    assert result['data']['done'] is None
    assert result['data']['planned']==['Tìm hiểu mô hình']
    result=parse_and_validate_email(SUBJECT,'Đã:\nViết bài, chạy thử mô hình',SENDER)
    assert result['data']['done']==[{'date':'','content':'Viết bài, chạy thử mô hình'}]
    result=parse_and_validate_email(SUBJECT,'Báo cáo đính kèm.',SENDER)
    assert result['is_valid']
    assert result['data']['done'] is None and result['data']['planned'] is None


def test_repeated_blocks_merge_without_validation_error():
    result=parse_and_validate_email(SUBJECT,'Đã:\nViệc 1\nĐã:\nViệc 2\nSẽ:\nViệc 3',SENDER)
    assert result['is_valid']
    assert [t['content'] for t in result['data']['done']]==['Việc 1','Việc 2']


def test_monthly_sender_mapping_still_required():
    result = parse_and_validate_email(SUBJECT, BODY, 'outsider@gmail.com')
    assert not result['is_valid']
    assert any(e['field'] == 'Sender' for e in result['invalid_fields'])


def test_monthly_export_has_no_accepted_status():
    message = EmailMessage()
    message['Subject'] = SUBJECT
    message['From'] = SENDER
    message.set_content(BODY + '\nStatus: Accepted\nStatus: Pending\nRanking: XYZ')
    event = analyze(message.as_bytes(), 'imap:mmlab@uit.edu.vn:INBOX:123:17', '2026-09-30T00:00:00+07:00')
    report = event['report']
    assert report['isValid']
    assert report['issues'] == []
    assert all(not report.get(k) for k in ('status','role','ranking','index','venue'))
    assert event['monthly_policy'] == MONTHLY_POLICY


def test_absent_blocks_stay_null_through_export_and_api_schema():
    message = EmailMessage()
    message['Subject'] = SUBJECT
    message['From'] = SENDER
    message.set_content('Báo cáo đính kèm.')
    event = analyze(message.as_bytes(), 'imap:mmlab@uit.edu.vn:INBOX:123:18', '2026-09-30T00:00:00+07:00')
    report = Report.model_validate(event['report'])
    assert report.isValid
    assert report.model_dump(mode='json')['monthlyTasks'] == {'done': None, 'planned': None}


def test_subject_never_validated_and_period_uses_receipt_in_vietnam():
    for subject in ('Báo cáo tháng', 'Báo cáo tháng 99/0000', 'Kết quả công việc', ''):
        message = EmailMessage()
        message['Subject'] = subject
        message['From'] = SENDER
        message.set_content('Đã:\nViết bài')
        event = analyze(message.as_bytes(), 'imap:mmlab@uit.edu.vn:INBOX:123:19', '2026-09-30T20:30:00+00:00')
        report = Report.model_validate(event['report'])
        assert report.isValid, report.issues
        assert report.date == '2026-10-01'
        assert report.reportPeriod == '2026-10'
        assert report.monthlyTasks.planned is None


def test_explicit_monthly_type_without_subject_or_blocks():
    result = parse_and_validate_email('', 'Type of Report: Monthly Report', SENDER)
    assert result['is_valid'], result
    assert result['category'] == 'Monthly Report'
    assert result['data']['done'] is None
    assert 'report_month' not in result['provenance']  # No guessing a date in text-only calls.


def reply(body, quote_header):
    message = EmailMessage()
    message['Subject'] = 'Re: [MMLab] Báo cáo công tác tháng 10/2026'
    message['From'] = SENDER
    reminder = 'Chào mọi người,\n\nMọi người gửi giúp báo cáo tháng 10/2026 về mmlab@uit.edu.vn nhé.\n\nCảm ơn mọi người.\nMMLab'
    message.set_content(body + '\n\n' + quote_header + '\n' + '\n'.join('> ' + line for line in reminder.splitlines()))
    return analyze(message.as_bytes(), 'imap:mmlab@uit.edu.vn:INBOX:123:18', '2026-10-25T16:00:00+07:00')


def test_reply_in_the_monthly_thread_is_the_report_without_the_quoted_reminder():
    """Members answer the reminder in its thread; Gmail quotes the reminder under an "On … wrote:" line in their language."""
    for header in ('On Sun, Oct 25, 2026 at 3:10 PM MMLab <mmlab@uit.edu.vn> wrote:',
                   'Vào CN, 25 thg 10, 2026 vào lúc 15:10 MMLab <mmlab@uit.edu.vn> đã viết:',
                   'Vào Th 6, 23 thg 10, 2026 vào lúc 09:00 MMLab <\nmmlab@uit.edu.vn> đã viết:',      # Gmail breaks long lines
                   'On Fri, Oct 23, 2026 at 9:00 AM MMLab <mmlab@uit.edu.vn>\nwrote:'):
        event = reply('Đã:\n- Viết bài báo A\nSẽ:\n- Nộp bài báo A', header)
        tasks = event['report']['monthlyTasks']
        assert event['report']['type'] == 'Báo cáo tháng', header
        assert [t['content'] for t in tasks['done']] == ['Viết bài báo A'], header
        assert tasks['planned'] == ['Nộp bài báo A'], header


def gmail(plain, html):
    message = EmailMessage()
    message['Subject'] = 'Báo cáo tháng 10/2026'
    message['From'] = SENDER
    message.set_content(plain)
    message.add_alternative(html, subtype='html')
    return analyze(message.as_bytes(), 'imap:mmlab@uit.edu.vn:INBOX:123:19', '2026-10-25T16:00:00+07:00')['report']['monthlyTasks']


def test_gmail_wrapped_plain_line_is_one_task_as_in_the_html_copy():
    """Gmail hard-wraps the plain-text copy near 76 columns; the HTML copy shows the line whole (25/10, Danh and Nghĩa)."""
    tasks = gmail('Sẽ:\n- Hoàn thiện cuốn tiểu luận tổng quan\n'
                  '- Tổ chức seminar học thuật chủ đề Personalized Image Segmentation with\n'
                  '3D-driven approach and In-context learning\n',
                  'Sẽ:<br><div dir="auto">- Hoàn thiện cuốn tiểu luận tổng quan</div><div dir="auto">- Tổ chức seminar học thuật '
                  'chủ đề Personalized Image Segmentation with 3D-driven approach and In-context learning</div>')
    assert tasks['planned'] == ['Hoàn thiện cuốn tiểu luận tổng quan',
                                'Tổ chức seminar học thuật chủ đề Personalized Image Segmentation with 3D-driven approach and In-context learning']
    tasks = gmail('Sẽ:\n\n   -\n\n   Đăng ký đề tài CS1.\n   -\n\n'
                  '   Tiếp tục thực hiện đề tài nghiên cứu: Query-based personalized image\n   generation.\n',
                  '<p>Sẽ:</p><ul><li><p>Đăng ký đề tài CS1.</p></li>'
                  '<li><p>Tiếp tục thực hiện đề tài nghiên cứu: Query-based personalized image generation.</p></li></ul>')
    assert tasks['planned'] == ['Đăng ký đề tài CS1.', 'Tiếp tục thực hiện đề tài nghiên cứu: Query-based personalized image generation.']


def test_lines_the_author_broke_stay_apart():
    long = 'Viết phần thực nghiệm cho bài báo gửi hội nghị quốc tế về phân đoạn ảnh'
    # the author pressed Enter: the HTML has two lines, so they stay two tasks even after a long line
    tasks = gmail(f'Sẽ:\n{long}\nNộp bài\n', f'<div>Sẽ:</div><div>{long}</div><div>Nộp bài</div>')
    assert tasks['planned'] == [long, 'Nộp bài']
    # short lines are never a wrap, whatever the HTML says
    tasks = gmail('Sẽ:\nĐọc bài\nNộp bài\n', '<div>Sẽ: Đọc bài Nộp bài</div>')
    assert tasks['planned'] == ['Đọc bài', 'Nộp bài']
