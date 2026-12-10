"""後臺、回饋及文件停用的回歸測試。不連線外部校網。"""
import importlib
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path, monkeypatch):
    core = importlib.import_module('02_後端服務.main')
    admin = importlib.import_module('02_後端服務.admin')
    db = tmp_path / 'test-admin.sqlite3'
    monkeypatch.setattr(admin, 'DB_FILE', db)
    admin.initialize()
    monkeypatch.setattr(core, 'store', core.Store(db))
    admin.configure_admin('aVeryStrongPassword2026')
    with TestClient(core.app) as client:
        yield client, core, admin


def login(c):
    res = c.post('/api/admin/login', json={'username':'admin','password':'aVeryStrongPassword2026'})
    assert res.status_code == 200, res.text
    return {'X-CSRF-Token':res.json()['csrf']}


def add_notice(core):
    core.store.save_batch([{
       'id':'abcdef012345678901','title':'114學年度公開選課公告',
       'url':'https://dean.ttu.edu.tw/p/405-1014-12345.php',
       'source':'教務處','source_code':'ADM-02','label':'admin',
       'date':'2026-11-24','summary':'公告測試摘要',
       'text':'114學年度選課時間公告測試文件內文僅為本地測試用途。'
    }])


def test_login_and_session(env):
    c,_,_ = env
    assert c.get('/api/admin/overview').status_code == 401
    assert c.post('/api/admin/login',json={'username':'admin','password':'wrong'}).status_code == 401
    h=login(c)
    assert c.get('/api/admin/session').json()['username']=='admin'
    assert c.get('/api/admin/overview').status_code==200
    assert c.post('/api/admin/logout',json={},headers=h).status_code==200
    assert c.get('/api/admin/session').status_code==401


def test_csrf_protection(env):
    c,_,_=env
    login(c)
    assert c.post('/api/admin/sync',json={'site':'not-valid'}).status_code==403
    assert c.post('/api/admin/sync',headers={'X-CSRF-Token':'wrong'},json={'site':'not-valid'}).status_code==403


def test_feedback_is_privately_trackable(env):
    c,_,_ = env
    res = c.post('/api/feedback',json={'type':'回答內容有誤','text':'這筆公告的文字好像過期了'})
    assert res.status_code==200
    info=res.json()
    assert info['status']=='pending'
    assert 'tracking_token' in info
    assert c.post('/api/feedback/track',json={'token':'x'*25}).status_code==404
    h=login(c)
    reports=c.get('/api/admin/feedback').json()['items']
    assert reports[0]['id']==info['id']
    done=c.post('/api/admin/feedback/'+info['id'],json={'status':'resolved','reply':'已核對資料來源，後續將更新公告。'},headers=h)
    assert done.status_code==200
    track=c.post('/api/feedback/track',json={'token':info['tracking_token']}).json()
    assert track['status']=='resolved'
    assert '更新公告' in track['admin_reply']
    assert 'tracking_token' not in str(c.get('/api/admin/feedback').json())


def test_document_review_disable_filters_search(env):
    c,core,_=env
    add_notice(core)
    assert len(core.store.search('選課公告'))>=1
    h=login(c)
    docs=c.get('/api/admin/documents').json()['items']
    assert docs[0]['id']=='abcdef012345678901'
    assert c.post('/api/admin/documents/abcdef012345678901/review',
                  headers=h,json={'status':'disabled','note':'版本不適用'}).status_code==200
    assert core.store.search('選課公告')==[]
    assert core.store.latest()==[]
    assert c.post('/api/admin/documents/abcdef012345678901/review',
                  headers=h,json={'status':'reviewed','note':'僅代表人工已檢視'}).status_code==200
    assert core.store.search('選課公告')


def test_routes_and_audit(env):
    c,_,_=env
    assert c.get('/admin').status_code==200
    assert c.get('/admin-assets/admin.css').status_code==200
    assert c.get('/api/admin/status').json()['configured'] is True
    h=login(c)
    assert c.get('/api/admin/sources').status_code==200
    assert c.get('/api/admin/audit').json()['items'][0]['action']=='login'


def test_password_length_policy(env):
    _,_,admin=env
    with pytest.raises(ValueError):
        admin.configure_admin('123')
