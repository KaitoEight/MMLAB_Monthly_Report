"""Regression tests: source updates reach drafts and every output without reset."""
import base64
import io
from datetime import datetime

from docx import Document
from sqlalchemy import select

from test_api import client, login
from test_monthly import scheduled, paper, doc_text
import monthly_service as service
import monthly_uploads
import store
from monthly_report import compose, VN

PERIOD = '2026-09'
URL = '/api/monthly/' + PERIOD
HEADERS = {'Origin': 'http://testserver'}


def put_source(record):
    with store.mutation() as conn:
        stmt = store.insert(store.reports).values(id=record['id'], mailbox=store.mailbox(), payload=record)
        conn.execute(stmt.on_conflict_do_update(index_elements=['id'], set_={'payload': stmt.excluded.payload}))


def edit_body(draft, **sections):
    return {**{k: draft[k] for k in ('revision', 'strategyLabel', 'signatory')},
            'sections': {k: sections.get(k, draft['sections'][k]) for k in ('a1', 'b1')}}


def test_live_add_update_remove_and_stable_revision(scheduled):
    login(scheduled)
    empty = scheduled.get(URL).json()
    first = paper()
    put_source(first)
    added = scheduled.get(URL).json()
    assert first['title'] in added['sections']['a1']
    assert added['revision'] == empty['revision'] + 1
    assert added['schoolSummary']['metrics']['paper']['scopus'] == 1
    assert scheduled.get(URL).json() == added
    put_source({**first, 'ranking': 'Q1', 'venue': 'NCAA'})
    updated = scheduled.get(URL).json()
    assert 'NCAA; Q1; Scopus' in updated['sections']['a1']
    assert updated['schoolSummary']['metrics']['paper']['ranks'] == {'Q1': 1}
    put_source({**first, 'deletedAt': store.now()})
    removed = scheduled.get(URL).json()
    assert not removed['sections']['a1']
    assert removed['schoolSummary']['metrics']['paper']['scopus'] == 0
    assert removed['revision'] == updated['revision'] + 1


def test_saved_edits_survive_additions_and_source_removal(scheduled):
    login(scheduled)
    first = paper()
    put_source(first)
    old = scheduled.get(URL).json()
    manual = 'Chuẩn bị tài liệu trao đổi nội bộ (Chế Quang Huy)'
    body = edit_body(old, a1=old['sections']['a1'] + '\n' + manual)
    saved = scheduled.put(URL, json=body, headers=HEADERS).json()
    second = paper(id='two', title='A second scientific publication')
    put_source(second)
    current = scheduled.get(URL).json()
    assert current['sections']['a1'].count(manual) == 1
    assert second['title'] in current['sections']['a1']
    assert current['revision'] == saved['revision'] + 1
    put_source({**first, 'deletedAt': store.now()})
    current = scheduled.get(URL).json()
    assert first['title'] not in current['sections']['a1']
    assert second['title'] in current['sections']['a1'] and manual in current['sections']['a1']
    # Reset previews must not discard saved manual edits until explicitly saved.
    reset = scheduled.get(URL + '?fresh=true').json()
    assert manual not in reset['sections']['a1']
    assert manual in scheduled.get(URL).json()['sections']['a1']


def test_same_line_conflict_keeps_manual_and_is_visible(scheduled):
    login(scheduled)
    put_source(paper())
    old = scheduled.get(URL).json()
    edited = old['sections']['a1'].replace('MAPR 2026', 'Venue do admin sửa')
    assert scheduled.put(URL, json=edit_body(old, a1=edited), headers=HEADERS).status_code == 200
    put_source(paper(venue='New source venue'))
    new = scheduled.get(URL).json()
    assert 'Venue do admin sửa' in new['sections']['a1']
    assert 'New source venue' not in new['sections']['a1']
    assert new['syncNotes'] and new['customized']
    assert scheduled.get(URL).json()['syncNotes'] == new['syncNotes']


def test_cleared_content_stays_removed_but_future_items_arrive(scheduled):
    login(scheduled)
    put_source(paper())
    old = scheduled.get(URL).json()
    assert scheduled.put(URL, json=edit_body(old, a1=''), headers=HEADERS).status_code == 200
    assert not scheduled.get(URL).json()['sections']['a1']
    put_source(paper(id='two', title='A new arrival after manual clearing'))
    new = scheduled.get(URL).json()
    assert paper()['title'] not in new['sections']['a1']
    assert 'A new arrival after manual clearing' in new['sections']['a1']


def test_source_arriving_while_typing_merges_on_save(scheduled):
    login(scheduled)
    old = scheduled.get(URL).json()
    put_source(paper())
    response = scheduled.put(URL, json=edit_body(old, b1='Kế hoạch do admin nhập'), headers=HEADERS)
    assert response.status_code == 200, response.text
    new = response.json()
    assert paper()['title'] in new['sections']['a1']
    assert new['sections']['b1'] == 'Kế hoạch do admin nhập'
    # A second editor using the old revision cannot overwrite this save.
    assert scheduled.put(URL, json=edit_body(old, b1='stale'), headers=HEADERS).status_code == 409
    assert scheduled.get(URL).json()['sections']['b1'] == new['sections']['b1']


def test_legacy_draft_archived_once_and_source_becomes_live(scheduled):
    login(scheduled)
    legacy = compose([paper(title='Stale source from old release')], PERIOD)
    legacy.update(revision=4, customized=True)
    legacy['sections']['b1'] = 'Ghi chú đã sửa ở phiên bản cũ'
    with store.mutation() as conn:
        conn.execute(store.insert(service.drafts).values(period=PERIOD, payload=legacy, revision=4))
    put_source(paper())
    new = scheduled.get(URL).json()
    assert new['legacyDraft'] == legacy
    assert 'Stale source' not in new['sections']['a1']
    assert paper()['title'] in new['sections']['a1']
    assert new['revision'] == 5
    put_source(paper(id='two', title='Another received publication'))
    assert scheduled.get(URL).json()['legacyDraft'] == legacy


def test_preview_word_and_scheduler_see_latest_without_opening_editor(scheduled):
    login(scheduled)
    old = scheduled.get(URL).json()
    assert scheduled.put(URL, json=edit_body(old), headers=HEADERS).status_code == 200
    put_source(paper())
    view = scheduled.get(URL + '/preview').json()
    member = next(row for row in view['discussion'] if row['id'] == 7)
    assert any(paper()['title'] in line for line in member['done'])
    assert '01 bài báo hội nghị' in view['school']['a1']
    put_source(paper(id='two', title='Latest work before download'))
    assert 'Latest work before download' in doc_text(scheduled.get(URL + '/discussion.docx').content)
    assert '02 bài báo hội nghị' in doc_text(scheduled.get(URL + '/school.docx').content)
    put_source(paper(id='three', title='Latest work before scheduled send'))
    assert service.enqueue_due(datetime(2026, 9, 28, 9, tzinfo=VN))
    with store.engine.connect() as conn:
        batch = conn.execute(select(service.batches.c.payload)).scalar_one()
    assert 'Latest work before scheduled send' in doc_text(base64.b64decode(batch['attachments'][0]['content']))
    # A dispatched batch remains an immutable snapshot and isn't enqueued again.
    put_source(paper(id='four', title='Work received after queueing'))
    assert not service.enqueue_due(datetime(2026, 9, 28, 10, tzinfo=VN))
    with store.engine.connect() as conn:
        assert conn.execute(select(service.batches.c.payload)).scalar_one() == batch


def test_docx_import_is_retained_after_source_update(scheduled):
    login(scheduled)
    document = Document()
    document.add_paragraph('Đã:')
    document.add_paragraph('Nội dung nhập từ Word riêng biệt')
    stream = io.BytesIO(); document.save(stream)
    uploaded = monthly_uploads.save(PERIOD, 'autosync-regression.docx', stream.getvalue())
    try:
        put_source(paper())
        new = scheduled.get(URL).json()
        assert 'Nội dung nhập từ Word riêng biệt' in new['sections']['a1']
        assert paper()['title'] in new['sections']['a1']
    finally:
        with store.mutation() as conn:
            conn.execute(monthly_uploads.uploads.delete().where(monthly_uploads.uploads.c.id == uploaded['id']))
