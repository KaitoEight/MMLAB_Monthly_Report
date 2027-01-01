import copy
from pathlib import Path
from urllib.parse import urlsplit
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from starlette.middleware.sessions import SessionMiddleware
from main import app, attempts
from test_confirmation import workflow, seed, get_link, VALID
from test_api import client
import intake
import store
from mail_threading import migrate_pending


@pytest.mark.parametrize('base', ['https://mmlab.uit.edu.vn/reporter', 'https://mmlab.uit.edu.vn/reporter/', 'http://localhost:8080/reporter'])
def test_public_url_supports_subpath(base,monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL',base)
    assert intake.public_base()==base.rstrip('/')


@pytest.mark.parametrize('base', ['https://site/reporter?x=1','https://user:password@site/reporter',
    'https://site/reporter#token','http://public.example/reporter','https://site/a/../reporter',
    'https://site//reporter','https://site/reporter%2fother','https://site\\other/reporter'])
def test_reject_invalid_public_url(base,monkeypatch):
    monkeypatch.setenv('PUBLIC_BASE_URL',base)
    with pytest.raises(ValueError):intake.public_base()


@pytest.mark.parametrize('status',['pending','retry','sent','unknown'])
def test_server_move_rebases_only_unsent_links_without_changing_tokens(workflow,monkeypatch,status):
    seed();original,token=get_link()
    with store.engine.begin() as conn:conn.execute(update(store.outbox).values(status=status))
    monkeypatch.setenv('PUBLIC_BASE_URL','https://mmlab.uit.edu.vn/reporter')
    migrate_pending()
    current,_=get_link()
    if status in ('pending','retry'):
        assert current['link']=='https://mmlab.uit.edu.vn/reporter/#confirm='+token
        assert current['link'] in current['body'] and 'localhost' not in current['body']
    else:assert current['link']==original['link']
    assert current['mailStatus']==status
    assert intake.view(token)['fields']


class StripPrefixProxy:
    """Model nginx proxy_pass with a trailing slash; root site remains separate."""
    async def __call__(self,scope,receive,send):
        if scope['type']!='http':return await app(scope,receive,send)
        assert scope['path'].startswith('/reporter/')
        forwarded={**scope,'path':scope['path'][len('/reporter'):],
                   'raw_path':scope['raw_path'][len(b'/reporter'):]}
        return await app(forwarded,receive,send)


def test_proxy_prefix_login_cookie_csrf_public_form_and_doc_download(workflow,monkeypatch):
    seed();_,token=get_link()
    monkeypatch.setenv('APP_ORIGIN','https://mmlab.uit.edu.vn')
    monkeypatch.setenv('PUBLIC_BASE_URL','https://mmlab.uit.edu.vn/reporter')
    # Match the options loaded at startup by the deployed service.
    middleware=next(m for m in app.user_middleware if m.cls is SessionMiddleware)
    before=copy.copy(middleware.kwargs)
    middleware.kwargs.update(path='/reporter',https_only=True)
    app.middleware_stack=None
    try:
        with TestClient(StripPrefixProxy(),base_url='https://mmlab.uit.edu.vn') as c:
            assert c.get('/reporter/api/health').json()=={'ok':True}
            assert c.get('/reporter/api/reports').status_code==401
            headers={'Origin':'https://mmlab.uit.edu.vn'}
            login=c.post('/reporter/api/login',headers=headers,json={'username':'admin','password':'test-password-123'})
            assert login.status_code==200,login.text
            cookie=login.headers['set-cookie'].lower()
            assert 'path=/reporter' in cookie and 'secure' in cookie and 'httponly' in cookie
            assert c.get('/reporter/api/reports').status_code==200
            assert c.post('/reporter/api/logout',headers={'Origin':'https://evil.example'}).status_code==403
            assert c.get('/reporter/api/monthly/2026-09/discussion.docx').content.startswith(b'PK')
            assert c.post('/reporter/api/logout',headers=headers).status_code==200
            # Public edit link works after logout, without admin identity.
            auth={**headers,'Authorization':'Bearer '+token}
            form=c.get('/reporter/api/paper-confirm',headers=auth)
            assert form.status_code==200
            result=c.post('/reporter/api/paper-confirm',headers=auth,json={'revision':form.json()['revision'],'fields':VALID})
            assert result.status_code==200,result.text
    finally:
        middleware.kwargs.clear();middleware.kwargs.update(before);app.middleware_stack=None


def test_two_domains_work_while_moving(client, monkeypatch):
    """mmlab.uit.edu.vn/reporter replaces flycody.cloud/reporter; links already sent keep working on the old one."""
    monkeypatch.setenv('APP_ORIGIN', 'https://mmlab.uit.edu.vn, https://flycody.cloud/')
    body = {'username': 'admin', 'password': 'wrong'}
    for origin in ('https://mmlab.uit.edu.vn', 'https://flycody.cloud'):
        assert client.post('/api/login', headers={'Origin': origin}, json=body).status_code == 401   # past the origin guard
    assert client.post('/api/login', headers={'Origin': 'https://evil.example'}, json=body).status_code == 403
    assert client.post('/api/login', headers={'Origin': 'https://mmlab.uit.edu.vn, https://flycody.cloud'}, json=body).status_code == 403
    monkeypatch.delenv('PUBLIC_BASE_URL', raising=False)
    assert intake.public_base() == 'https://mmlab.uit.edu.vn'                                      # the first one is the main site


def test_old_domain_only_forwards_to_the_new_one():
    """flycody.cloud keeps no app of its own: it sends every address to mmlab.uit.edu.vn with the path unchanged,
    so the links already sitting in people's mail still open the right page."""
    conf = (Path(__file__).resolve().parents[2] / 'nginx.reporter.conf').read_text(encoding='utf-8')
    app_server, old_server = conf.split('server_name flycody.cloud;')
    assert 'listen 80 default_server;' in app_server      # every other name (and the bare IP) still gets the app
    assert 'map $args $moved_args' in app_server          # the query string is carried over, not dropped
    assert 'return 302 https://mmlab.uit.edu.vn$uri?$moved_args;' in old_server
    assert 'return 302 https://mmlab.uit.edu.vn/reporter/?from=flycody;' in old_server   # the bare / lands in the app
    assert '301' not in old_server          # a permanent redirect sticks in browsers and leaves no way back
    assert 'proxy_pass' not in old_server   # nothing is served from the old address any more
