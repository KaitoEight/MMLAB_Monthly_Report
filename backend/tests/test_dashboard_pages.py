"""A reload on any page of the dashboard must return the app (it once returned {"error":"Not Found"} for a new page)."""
import re
from pathlib import Path
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
import main

NAVIGATION = Path(__file__).resolve().parents[2] / 'frontend' / 'src' / 'lib' / 'navigation.ts'


def menu_paths():
    block = re.search(r'viewPaths\s*=\s*\{(.*?)\}\s*as const', NAVIGATION.read_text(encoding='utf-8'), re.S).group(1)
    return re.findall(r"\w+\s*:\s*'([\w-]+)'", block)


@pytest.fixture
def site(tmp_path):
    (tmp_path / 'index.html').write_text('<!doctype html><div id="root"></div>', encoding='utf-8')
    (tmp_path / 'app.js').write_text('console.log(1)', encoding='utf-8')
    (tmp_path / 'favicon.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding='utf-8')
    (tmp_path / 'assets').mkdir()
    (tmp_path / 'assets' / 'index.js').write_text('console.log(2)', encoding='utf-8')
    application = FastAPI()

    @application.get('/api/ping')
    def ping():
        return {'ok': True}

    main.add_dashboard_pages(application, tmp_path)
    return TestClient(application)


def test_every_page_of_the_menu_is_served_on_reload(site):
    paths = menu_paths()
    assert {'reports', 'member', 'monthly', 'ncs'} <= set(paths)                      # the parser found the menu
    for path in paths + ['dashboard', 'documents', 'deleted', 'duplicates']:   # old links still open the app
        r = site.get('/' + path)
        assert r.status_code == 200 and 'id="root"' in r.text and r.headers['cache-control'] == 'no-store', path


def test_unknown_addresses_and_the_api_keep_their_own_answers(site):
    assert site.get('/nope').status_code == 404
    assert site.get('/api/ping').json() == {'ok': True}
    assert site.get('/app.js').status_code == 200 and 'console.log' in site.get('/app.js').text


def test_files_at_the_top_of_the_build_are_not_hidden_by_the_page_route(site):
    favicon = site.get('/favicon.svg')                                                # the tab icon used to answer {"error":"Not Found"}
    assert favicon.status_code == 200 and favicon.headers['content-type'].startswith('image/svg')
    assert site.get('/assets/index.js').status_code == 200                              # files in folders were never affected
    assert site.get('/assets').status_code == 404                                       # a folder is not a file
    assert site.get('/..%2Fsecret').status_code == 404 and site.get('/%2e%2e').status_code == 404
