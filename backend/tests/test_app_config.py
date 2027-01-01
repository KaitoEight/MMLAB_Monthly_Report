"""Links and times an admin sets in the app: what is saved wins, what is not falls back to .env, then to the code."""
from datetime import datetime
import app_config
import monthly_service
import report_mailing
from test_api import client, login
from test_member_accounts import sign_in

FORM = 'https://docs.google.com/forms/d/e/1FAIpQLSfTEST/viewform'
HEADERS = {'Origin': 'http://testserver'}


def settings(response):
    return {s['key']: s for group in response.json()['groups'] for s in group['settings']}


def save(client, values, expect=200):
    r = client.put('/api/config', headers=HEADERS, json={'values': values})
    assert r.status_code == expect, r.text
    return r


def test_a_setting_falls_back_to_env_then_to_the_code(client, monkeypatch):
    login(client)
    monkeypatch.delenv('SCHOOL_FORM_UNIT', raising=False)
    assert settings(client.get('/api/config'))['SCHOOL_FORM_UNIT']['value'] == app_config.DEFAULTS['SCHOOL_FORM_UNIT']
    monkeypatch.setenv('SCHOOL_FORM_UNIT', 'Đơn vị trong .env')
    app_config.reset_cache()
    shown = settings(client.get('/api/config'))['SCHOOL_FORM_UNIT']
    assert shown['value'] == 'Đơn vị trong .env' and shown['changed'] is False


def test_what_an_admin_saves_is_used_at_once(client, monkeypatch):
    login(client)
    monkeypatch.setenv('SCHOOL_FORM_UNIT', 'Đơn vị trong .env')
    save(client, {'SCHOOL_FORM_UNIT': 'Phòng thí nghiệm mới  '})
    assert app_config.value('SCHOOL_FORM_UNIT') == 'Phòng thí nghiệm mới'      # trimmed, and no restart needed
    assert settings(client.get('/api/config'))['SCHOOL_FORM_UNIT']['changed'] is True


def test_saving_the_default_hands_the_setting_back_to_env(client, monkeypatch):
    login(client)
    save(client, {'SCHOOL_FORM_UNIT_CODE': '12'})
    assert app_config.value('SCHOOL_FORM_UNIT_CODE') == '12'
    save(client, {'SCHOOL_FORM_UNIT_CODE': app_config.DEFAULTS['SCHOOL_FORM_UNIT_CODE']})
    monkeypatch.setenv('SCHOOL_FORM_UNIT_CODE', '9')
    app_config.reset_cache()
    assert app_config.value('SCHOOL_FORM_UNIT_CODE') == '9'                    # the row is gone, .env decides again


def test_a_wrong_value_is_refused_and_nothing_is_saved(client):
    login(client)
    for values in ({'SCHOOL_FORM_URL': 'https://example.test/form'},
                   {'SCHOOL_FORM_ENTRIES_JSON': '{"month": "123456"}'},
                   {'SCHOOL_FORM_ENTRIES_JSON': '{"khong_co_o_nay": "entry.1"}'},
                   {'MONTHLY_SEND_HOUR': '24'}, {'MONTHLY_SEND_WEEKDAY': '-1'},
                   {'REMINDER_DAYS_BEFORE': 'thứ Sáu'}, {'POLL_SECONDS': '10'},
                   {'SCHOOL_REMINDER_TO': 'khong-phai-email'}, {'SCHOOL_FORM_UNIT': ' '},
                   {'GUIDE_URL': 'javascript:alert(1)'}, {'KHONG_CO_THAM_SO_NAY': 'x'}):
        save(client, values, expect=422)
    assert app_config.stored() == {}


def test_the_sending_schedule_follows_the_settings(client):
    login(client)
    assert monthly_service.due_date(2026, 12) == datetime(2026, 12, 28, 9, 0, tzinfo=monthly_service.VN)   # last Monday
    assert monthly_service.reminder_date(2026, 12) == datetime(2026, 12, 25, 9, 0, tzinfo=monthly_service.VN)
    assert monthly_service.school_reminder_date(2026, 12).hour == 9
    save(client, {'MONTHLY_SEND_WEEKDAY': '2', 'MONTHLY_SEND_HOUR': '14', 'REMINDER_DAYS_BEFORE': '7',
                  'SCHOOL_REMINDER_HOUR': '8'})
    assert monthly_service.due_date(2026, 12) == datetime(2026, 12, 30, 14, 0, tzinfo=monthly_service.VN)  # last Wednesday
    assert monthly_service.reminder_date(2026, 12) == datetime(2026, 12, 23, 14, 0, tzinfo=monthly_service.VN)
    assert monthly_service.school_reminder_date(2026, 12) == datetime(2026, 12, 31, 8, tzinfo=monthly_service.VN)


def test_a_saved_form_address_and_its_question_ids_are_used(client, monkeypatch):
    login(client)
    monkeypatch.setenv('SCHOOL_FORM_URL', 'https://docs.google.com/forms/d/e/1FAIpQLScu/viewform')
    save(client, {'SCHOOL_FORM_URL': FORM + '?usp=sharing',                     # pasted with its sharing tail
                  'SCHOOL_FORM_ENTRIES_JSON': '{"month": "entry.9", "unit": "entry.8"}'})
    import school_form_link
    assert school_form_link.form_url() == FORM
    assert school_form_link.entries() == {'month': 'entry.9', 'unit': 'entry.8'}


def test_who_gets_the_school_reminder_is_a_setting(client):
    login(client)
    save(client, {'SCHOOL_REMINDER_TO': 'thay@uit.edu.vn , tro-ly@uit.edu.vn', 'SCHOOL_REMINDER_CC': 'ai-do@gm.uit.edu.vn'})
    assert report_mailing.form_reminder_recipients() == (['thay@uit.edu.vn', 'tro-ly@uit.edu.vn'], ['ai-do@gm.uit.edu.vn'])


def test_the_guide_link_goes_into_the_reminder_mail(client):
    login(client)
    assert 'Hướng dẫn' not in report_mailing.reminder_body('2026-10', '2026-11')
    save(client, {'GUIDE_URL': 'https://docs.google.com/document/d/abc123/edit'})
    assert 'Hướng dẫn chi tiết gửi báo cáo tháng tại link sau: https://docs.google.com/document/d/abc123/edit' \
        in report_mailing.reminder_body('2026-10', '2026-11')


def test_only_staff_may_read_or_change_the_settings(client, monkeypatch):
    assert client.get('/api/config').status_code == 401            # nobody signed in
    assert client.put('/api/config', headers=HEADERS, json={'values': {}}).status_code == 401
    monkeypatch.setenv('MEMBER_PASSWORD', 'member-pass')
    assert sign_in(client, 'thindv', 'member-pass').status_code == 200
    assert client.get('/api/config').status_code == 403
    assert client.put('/api/config', headers=HEADERS, json={'values': {'SCHOOL_FORM_UNIT_CODE': '3'}}).status_code == 403
    assert app_config.stored() == {}
