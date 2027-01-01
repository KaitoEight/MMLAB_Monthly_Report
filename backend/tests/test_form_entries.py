"""An admin only pastes a form's link; the question ids behind it are worked out on Lưu and never shown."""
import json
import pytest
import app_config
import form_entries
import school_form_link
from test_api import client, login
from test_app_config import FORM, HEADERS, save, settings

OTHER = 'https://docs.google.com/forms/d/e/1FAIpQLSfOTHER/viewform'
SCHOOL = '&'.join(f'entry.{n}=x' for n in range(5, 13))


def page(*questions):
    """A form page as Google serves it: each question is [id, title, help, type, [[entry id, ...]]]."""
    items = [[i, title, None, 0, [[entry, None, 0]]] for i, (title, entry) in enumerate(questions)]
    items.insert(1, [99, 'Một đoạn giới thiệu', None, 6, None])     # a heading has no answer box
    return f'<script>var FB_PUBLIC_LOAD_DATA_ = {json.dumps([None, ["", items]], ensure_ascii=False)};</script>'


class Page:
    def __init__(self, text):
        self.text = text


def served(monkeypatch, text):
    asked = []
    monkeypatch.setattr(form_entries.requests, 'get', lambda url, **kw: asked.append(url) or Page(text))
    return asked


def test_the_question_ids_are_not_on_the_page(client):
    login(client)
    shown = settings(client.get('/api/config'))
    assert 'SCHOOL_FORM_URL' in shown and not any(key.endswith('_ENTRIES_JSON') for key in shown)


def test_a_new_open_form_is_read_when_its_link_is_saved(client, monkeypatch):
    login(client)
    asked = served(monkeypatch, page(('Tháng-Năm(mm-yyyy)', 11), ('Đơn vị', 22), ('Nội dung', 33)))
    save(client, {'ATTENDANCE_FORM_URL': OTHER + '?usp=sharing'})
    assert asked == [OTHER]
    assert school_form_link.form_url('ATTENDANCE_FORM') == OTHER
    assert json.loads(app_config.value('ATTENDANCE_FORM_ENTRIES_JSON')) == {'month': 'entry.11', 'unit': 'entry.22', 'content': 'entry.33'}


def test_the_same_form_keeps_its_ids_and_is_not_read(client, monkeypatch):
    login(client)
    asked = served(monkeypatch, '')
    save(client, {'ATTENDANCE_FORM_URL': app_config.DEFAULTS['ATTENDANCE_FORM_URL'] + '?usp=sf_link'})
    assert asked == [] and app_config.value('ATTENDANCE_FORM_ENTRIES_JSON') == app_config.DEFAULTS['ATTENDANCE_FORM_ENTRIES_JSON']


def test_a_form_behind_a_sign_in_takes_a_prefilled_link(client, monkeypatch):
    login(client)
    served(monkeypatch, '<html>Sign in</html>')
    refused = save(client, {'SCHOOL_FORM_URL': FORM}, expect=422).json()['error']
    assert refused.startswith('Form báo cáo nộp trường: ') and 'link điền sẵn' in refused and app_config.stored() == {}
    save(client, {'SCHOOL_FORM_URL': f'{FORM}?usp=pp_url&{SCHOOL}'})
    assert school_form_link.form_url() == FORM                    # kept without the answers
    assert school_form_link.entries()['unitCode'] == 'entry.7' and school_form_link.entries()['recommendations'] == 'entry.12'


def test_a_date_question_counts_once():
    dated = FORM + '?usp=pp_url&entry.1_year=2026&entry.1_month=10&entry.1_day=1&entry.2=x&entry.3=y'
    got = form_entries.complete({'ATTENDANCE_FORM_URL': dated})
    assert json.loads(got['ATTENDANCE_FORM_ENTRIES_JSON'])['month'] == 'entry.1'


@pytest.mark.parametrize('link,problem', [(OTHER + '?usp=pp_url&entry.1=a', None),
                                          (FORM + '?usp=pp_url&entry.1=a&entry.2=b', 'form có 2 câu, app cần 8 câu')])
def test_a_wrong_prefilled_link_is_refused(link, problem):
    if problem is None:      # another form's link is simply that form; it is the address the admin meant
        assert form_entries.from_link(link, (('a', 'A'),), link) == '{"a": "entry.1"}'
        with pytest.raises(form_entries.Problem, match='form khác'):
            form_entries.from_link(link, (('a', 'A'),), FORM)
        return
    with pytest.raises(form_entries.Problem, match=problem):
        form_entries.complete({'SCHOOL_FORM_URL': link})


def test_an_open_form_with_other_questions_is_refused(client, monkeypatch):
    login(client)
    served(monkeypatch, page(('Tháng', 1), ('Đơn vị', 2)))
    assert 'form có 2 câu, app cần 3 câu' in save(client, {'ATTENDANCE_FORM_URL': OTHER}, expect=422).json()['error']
