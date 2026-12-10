"""一鍵初審／批次標記的回歸測試；只用本機 SQLite，不要求校網。"""
import importlib
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api(tmp_path,monkeypatch):
    core=importlib.import_module('02_後端服務.main')
    admin=importlib.import_module('02_後端服務.admin')
    db=tmp_path/'batch.sqlite3'
    monkeypatch.setattr(admin,'DB_FILE',db)
    admin.initialize()
    monkeypatch.setattr(core,'store',core.Store(db))
    admin.configure_admin('aVeryStrongPassword2026')
    with TestClient(core.app) as client:
        yield client,core,admin


def insert(core,docid='ababababababababab',text=None,date=None,source='教務處',url=None,title='轉系申請辦理流程及官方公告'):
    core.store.save_batch([{'id':docid,'title':title,'url':url or 'https://reg.ttu.edu.tw/p/405-1032-321.php',
        'source':source,'source_code':'ADM-02','label':'admin',
        'date':date or datetime.now(timezone.utc).date().isoformat(),
        'summary':'這只是本地測試資料，不代表校方內容',
        'text':text if text is not None else '這是用於測試自動資料完整性檢查的公告段落。'*12}])


def login(c):
    r=c.post('/api/admin/login',json={'username':'admin','password':'aVeryStrongPassword2026'})
    assert r.status_code==200,r.text
    return {'X-CSRF-Token':r.json()['csrf']}


def test_reject_guest_and_missing_csrf(api):
    c,core,_=api
    insert(core)
    assert c.post('/api/admin/documents/auto-screen',json={}).status_code==401
    login(c)
    assert c.post('/api/admin/documents/auto-screen',json={}).status_code==403


def test_auto_screen_does_not_auto_review(api):
    c,core,_=api
    insert(core)
    h=login(c)
    result=c.post('/api/admin/documents/auto-screen',headers=h,json={})
    assert result.status_code==200,result.text
    assert result.json()['eligible']==1
    assert result.json()['manual_required']==0
    assert result.json()['items'][0]['eligible'] is True
    assert c.get('/api/admin/documents',params={'status':'pending'}).json()['total']==1
    assert c.get('/api/admin/audit').json()['items'][0]['action']=='document_auto_screen'


def test_partial_or_external_document_requires_manual(api):
    c,core,_=api
    insert(core,docid='cdcdcdcdcdcdcdcdcd',text='只有一句話',url='https://other.example.org/news')
    insert(core,docid='ededededededededed',date='2019-01-01')
    h=login(c)
    r=c.post('/api/admin/documents/auto-screen',headers=h,json={})
    assert r.status_code==200,r.text
    assert r.json()['manual_required']==2
    assert r.json()['eligible']==0
    assert any('網址' in msg for x in r.json()['items'] for msg in x['reasons'])
    assert any('兩年' in msg for x in r.json()['items'] for msg in x['reasons'])


def test_batch_requires_explicit_acknowledgement(api):
    c,core,_=api
    insert(core)
    h=login(c)
    c.post('/api/admin/documents/auto-screen',headers=h,json={})
    url='/api/admin/documents/batch-reviewed'
    assert c.post(url,headers=h,json={'ids':['ababababababababab'],'confirmed':False}).status_code==400
    assert c.get('/api/admin/documents',params={'status':'pending'}).json()['total']==1
    r=c.post(url,headers=h,json={'ids':['ababababababababab'],'confirmed':True})
    assert r.status_code==200,r.text
    assert r.json()['officially_verified'] is False
    assert c.get('/api/admin/documents',params={'status':'reviewed'}).json()['total']==1
    assert c.get('/api/admin/audit').json()['items'][0]['action']=='document_bulk_reviewed'


def test_recheck_if_document_updated_after_screen(api):
    c,core,_=api
    insert(core)
    h=login(c)
    c.post('/api/admin/documents/auto-screen',headers=h,json={})
    insert(core,text='新版本的正文內容，需要再次確認。'*20)
    r=c.post('/api/admin/documents/batch-reviewed',headers=h,json={'ids':['ababababababababab'],'confirmed':True})
    assert r.status_code==409
    assert c.get('/api/admin/documents',params={'status':'pending'}).json()['total']==1


def test_prevent_duplicates_atomic_batch(api):
    c,core,_=api
    insert(core)
    insert(core,docid='123412341234123412',title='另一份有效的教務公告與說明',url='https://reg.ttu.edu.tw/p/405-1032-122.php')
    h=login(c)
    c.post('/api/admin/documents/auto-screen',headers=h,json={})
    uri='/api/admin/documents/batch-reviewed'
    r=c.post(uri,headers=h,json={'ids':['ababababababababab','ababababababababab'],'confirmed':True})
    assert r.status_code==400
    assert c.get('/api/admin/documents',params={'status':'pending'}).json()['total']==2


def test_different_ids_identical_title_needs_review(api):
    c,core,_=api
    insert(core)
    insert(core,docid='121212121212121212',url='https://reg.ttu.edu.tw/p/405-1032-987.php')
    h=login(c)
    r=c.post('/api/admin/documents/auto-screen',headers=h,json={})
    assert r.json()['manual_required']==2
