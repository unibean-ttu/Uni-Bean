"""高準確率防呆回歸測試：這些不是「98% 準確率」的證明。"""
from importlib import import_module
from fastapi.testclient import TestClient

m = import_module('02_後端服務.main')
q = import_module('02_後端服務.quality')


def record(title, body='', role='student'):
    return {'id':'r1', 'title':title, 'url':'https://dean.ttu.edu.tw/p/405-123.php',
            'source':'教務處', 'source_code':'dean', 'date':'2026-11-20',
            'summary':body[:200], 'text':body, 'label':'教務'}


def test_role_mismatch_rejected():
    docs = [record('校友申請成績單辦法')]
    assert not q.assess_evidence('我要申請成績單', docs, 'student')['eligible']
    response = m.answer_from_sources('我要申請成績單', docs, 'student')
    assert response['status'] == 'mismatch'
    assert not response['sources']


def test_alumni_match_allowed():
    docs = [record('校友申請成績單辦法')]
    assert q.assess_evidence('我要申請成績單', docs, 'alumni')['eligible']
    r = m.answer_from_sources('我要申請成績單', docs, 'alumni')
    assert r['evidence_status'] == 'title_only'
    assert r['verified_by_school'] is False


def test_year_mismatch_rejected():
    docs = [record('114學年度修業相關規定')]
    assert not q.assess_evidence('115學年度修業規定', docs, 'student')['eligible']
    assert q.assess_evidence('114學年度修業規定', docs, 'student')['eligible']


def test_private_info_denied():
    result = q.safe_fallback('我的剩餘學分還差多少', [], 'student')
    assert result['status'] == 'restricted'
    assert result['sources'] == []


def test_explicit_conflicting_role_denied():
    r = q.safe_fallback('我是校友要申請成績單', [], 'student')
    assert r['status'] == 'needs_clarification'


def test_complete_body_is_summarized_with_source():
    body = '依公告內容辦理相關申請，適用條件須參照該公告完整規定。'*7
    r = m.answer_from_sources('我要申請證明文件', [record('證明文件申請公告',body)], 'student')
    assert r['evidence_status'] == 'body_summary'
    assert r['verified_by_school'] is False
    assert len(r['answer']) < len(body)
    assert r['sources'][0]['excerpt']


def test_title_only_does_not_invent_steps():
    r = m.answer_from_sources('證明文件多少錢', [record('證明文件申請辦法')], 'student')
    assert r['steps'] == []
    assert '尚無足夠' in r['answer']


def test_database_keeps_full_body_after_title_refresh(tmp_path):
    store = m.Store(tmp_path/'keep.sqlite')
    first = record('測試公告標題', '已取得的官方公告完整內文內容。'*9)
    store.save_batch([first])
    later = record('測試公告標題')
    store.save_batch([later])
    with store.connect() as con:
        body = con.execute('select text from notices where id=?',('r1',)).fetchone()[0]
    assert '已取得的官方公告完整內文' in body


def test_quality_status_does_not_fake_accuracy():
    body = TestClient(m.app).get('/api/quality/status').json()
    assert body['target_accuracy'] == 0.98
    assert body['measured_accuracy'] is None


def test_private_chat_short_circuits_retrieval(monkeypatch, tmp_path):
    st = m.Store(tmp_path/'only.sqlite')
    monkeypatch.setattr(m, 'store', st)
    res = TestClient(m.app).post('/api/chat', json={'question':'我的成績是多少', 'role':'student'})
    assert res.status_code == 200
    assert res.json()['status'] == 'restricted'


def test_google_maps_destination_remains_single_university():
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1]/'01_使用者端'/'app.js').read_text(encoding='utf-8')
    assert 'google.com/maps/dir/' in js
    assert '台北市中山區中山北路三段40號' in js
