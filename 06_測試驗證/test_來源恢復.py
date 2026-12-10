from pathlib import Path
import json
from importlib import import_module
from fastapi.testclient import TestClient
from urllib.parse import urlparse
import pytest

m=import_module('02_後端服務.main')
reg=import_module('02_後端服務.registry')
ROOT=Path(__file__).resolve().parents[1]


def test_restore_full_directory_from_old_inventory():
    assert m._registry['counts']['admin']==17
    assert m._registry['counts']['academic']==20
    assert m._registry['counts']['student_service']==13
    assert len(m.OFFICES)==50
    assert len({o['code'] for o in m.OFFICES})==50


def test_official_landing_pages_new_and_old_department():
    bycode={x['code']:x for x in m.OFFICES}
    assert bycode['ACA-09']['url']=='https://bim.ttu.edu.tw/'
    assert bycode['ACA-10']['legacy']
    assert bycode['ACA-11']['legacy']
    assert bycode['ACA-11']['url']=='https://mis.ttu.edu.tw/'


def test_alumni_external_is_navigation_only():
    external=next(e for e in m._registry['all_entries'] if e['code']=='ADM-17')
    assert not external['crawl_enabled']
    assert not m.is_official(external['url'])
    assert all(reg.university_host(s.url) for s in m.SOURCES)


def test_avoids_duplicate_hosts_and_skips_legacy_crawl():
    hosts=[urlparse(s.url).hostname for s in m.SOURCES]
    assert len(hosts)==len(set(hosts))
    assert not ({'ACA-10','ACA-11'} & {s.code for s in m.SOURCES})
    assert any(s.code=='ACA-09' for s in m.SOURCES)


def test_frontend_offline_directory_matches_backend():
    txt=(ROOT/'01_使用者端/校務單位清單.js').read_text(encoding='utf-8')
    data=json.loads(txt.split('window.UNIBEAN_DIRECTORY = ',1)[1].rstrip().removesuffix(';'))
    assert len(data)==len(m.OFFICES)
    assert {x['code'] for x in data}=={x['code'] for x in m.OFFICES}
    assert 'data-filter="student_service"' in (ROOT/'01_使用者端/index.html').read_text(encoding='utf-8')


def test_coverage_survives_new_application_process_db(monkeypatch,tmp_path):
    db=tmp_path/'states.sqlite3'
    st=m.Store(db)
    st.save_source_checks([{'code':'ACA-09','name':'事業與資訊經營學系','url':'https://bim.ttu.edu.tw/',
       'status':'no_items','received':0,'reason':'not parsed'}])
    reopened=m.Store(db)
    assert reopened.get_source_checks()['ACA-09']['status']=='no_items'
    monkeypatch.setattr(m,'store',reopened)
    resp=TestClient(m.app).get('/api/official/coverage').json()
    assert resp['directory_counts']['admin']==17
    assert resp['checked_sites']==1
    assert any(x['code']=='ACA-09' and x['status']=='no_items' for x in resp['items'])


def test_single_site_refresh_without_network(monkeypatch,tmp_path):
    st=m.Store(tmp_path/'only.sqlite3')
    monkeypatch.setattr(m,'store',st)
    calls=[]
    def mocked(url):
        calls.append(url)
        return '<html><section class="mlist"><a href="/p/405-123-456.php">今年度學期課程相關公告</a></section></html>'
    monkeypatch.setattr(m,'fetch_html',mocked)
    code='ACA-09'
    report=m.refresh(force=True,site_code=code)
    assert len(report['sites'])==1
    assert report['sites'][0]['code']==code
    assert st.count()==1
    assert all(url.startswith('https://bim.ttu.edu.tw/') for url in calls)


def test_unknown_site_code_blocked_without_fetch(monkeypatch):
    def fail(*args):
        raise AssertionError('unexpected network')
    monkeypatch.setattr(m,'fetch_html',fail)
    resp=TestClient(m.app).get('/api/official/announcements?fresh=true&site=evil.example')
    assert resp.status_code==404
    with pytest.raises(ValueError):m.refresh(force=True,site_code='ADM-17')


def test_old_topics_are_only_metadata_not_crawled():
    client=TestClient(m.app)
    obj=client.get('/api/official/topics').json()
    assert len(obj['items'])==30
    assert all(x['text_available'] is False for x in obj['items'])
    assert all(x['review_status']=='needs_staff_review' for x in obj['items'])


def test_map_still_only_routes_to_tatung():
    html=(ROOT/'01_使用者端/index.html').read_text(encoding='utf-8')
    js=(ROOT/'01_使用者端/app.js').read_text(encoding='utf-8')
    assert 'id="mapOrigin"' in html
    assert 'id="mapNavigate"' in html
    assert 'function updateMapRoute()' in js
    assert 'destination: "大同大學' in js
    assert '校內建築搜尋' not in js
