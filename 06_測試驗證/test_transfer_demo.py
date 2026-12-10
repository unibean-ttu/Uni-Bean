"""轉系專題的來源正確性與無網路模式回歸測試。"""
from pathlib import Path
from importlib import import_module
from fastapi.testclient import TestClient

m=import_module('02_後端服務.main')
t=import_module('02_後端服務.transfer_demo')
client=TestClient(m.app)


def ask(q):
    r=client.post('/api/chat',json={'question':q,'role':'student'})
    assert r.status_code==200
    return r.json()


def test_transfer_sources_are_real_approved_urls():
    docs=t.source_records()
    assert len(docs)==4
    assert all(t._url_allowed(d['url']) for d in docs)
    assert all(d['url'].startswith('https://reg.ttu.edu.tw/') for d in docs)


def test_transfer_not_transfer_student_category():
    assert t.transfer_query('想了解轉系申請')
    assert not t.transfer_query('轉學生錄取名單')


def test_landing_endpoint_honest_status():
    r=client.get('/api/official/transfer')
    assert r.status_code==200
    body=r.json()
    assert len(body['items'])==4
    assert '已查閱' in body['note']
    assert body['snapshot_date']=='2026-11-24'


def test_general_demo_has_sources_and_steps():
    d=ask('大同大學轉系要怎麼申請？')
    assert d['evidence_status']=='reviewed_snapshot_not_live'
    assert d['verified_by_school'] is False
    assert len(d['steps'])==3
    assert any('轉系辦法' in s['title'] for s in d['sources'])


def test_115_cse_conditions_are_specific():
    d=ask('115學年度轉入資訊工程學系需要什麼條件？')
    assert 'I1251' in d['answer'] and 'I1252' in d['answer']
    assert '面談' in d['answer']
    assert any('115學年度' in s['title'] for s in d['sources'])


def test_114_cannot_use_115_conditions():
    d=ask('114學年度轉入資工系的規定？')
    assert '不能拿115學年度' in d['answer']
    assert 'I1251' not in d['answer']


def test_transfer_current_date_not_invented():
    # 2026-12-08 起有官方 115 學年度行事曆（轉系申請 116/5/3～5/10）：只回答行事曆記載的日期並附來源，不編造。
    d=ask('現在轉系截止日期是哪一天？')
    assert d['evidence_status'] == 'official_calendar'
    assert '116/5/3' in d['answer'] and '116/5/10' in d['answer']
    assert '5/11' not in d['answer']
    assert d['sources'][0]['url'].startswith('https://reg.ttu.edu.tw/')
    assert '轉系公告為準' in d['tip']


def test_form_reference_and_minor_condition():
    d=ask('轉系申請書在哪裡下載？')
    assert '未滿20歲' in d['answer']
    assert any('轉系申請書' in s['title'] for s in d['sources'])


def test_private_data_request_blocked():
    d=ask('我的成績可以轉系嗎？')
    assert d['status']=='restricted'
    assert not d['sources']


def test_url_allowlist_rejects_trick_domains():
    assert not t._url_allowed('https://reg.ttu.edu.tw.evil.example/a')
    assert not t._url_allowed('http://reg.ttu.edu.tw/a')
    assert not t._url_allowed('https://reg.ttu.edu.tw:8443/a')


def test_live_sync_with_offline_fixtures(monkeypatch,tmp_path):
    store=m.Store(tmp_path/'test_transfer.sqlite3')
    monkeypatch.setattr(t,'SYNC_LOG',tmp_path/'sync.json')
    monkeypatch.setattr(t,'fetch_pdf_text',lambda url:('可擷取的校方PDF文字。'*10,b'%PDF-fixture'))
    monkeypatch.setattr(t,'fetch_html_text',lambda url:'這是公開網站測試文案。'*10)
    monkeypatch.setattr(t.time,'sleep',lambda seconds:None)
    report=t.sync_transfer(store,save_pdf=False)
    assert report['ok']==4 and report['failed']==0
    assert store.count()==4
    assert t.last_sync()['ok']==4


def test_failed_live_fetch_does_not_delete_snapshot(monkeypatch,tmp_path):
    store=m.Store(tmp_path/'test_fail.sqlite3')
    t.load_snapshot(store)
    monkeypatch.setattr(t,'SYNC_LOG',tmp_path/'failed.json')
    def fail(*args):raise OSError('offline fixture')
    monkeypatch.setattr(t,'fetch_pdf_text',fail)
    monkeypatch.setattr(t,'fetch_html_text',fail)
    monkeypatch.setattr(t.time,'sleep',lambda seconds:None)
    report=t.sync_transfer(store,save_pdf=False)
    assert report['failed']==4
    assert store.count()==4
    assert 'failed' in report
