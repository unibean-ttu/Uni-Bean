"""回歸測試：轉出/轉入方向與 JSON 學年度一致性（不使用外部連線）。"""
from importlib import import_module
from fastapi.testclient import TestClient

transfer=import_module('02_後端服務.transfer_demo')
app=import_module('02_後端服務.main').app
client=TestClient(app)

def ask(q):
    r=client.post('/api/chat',json={'question':q,'role':'student'})
    assert r.status_code==200
    return r.json()

def test_json_source_year_and_urls():
    data=transfer.criteria_registry()
    assert data['academic_year']==115
    assert data['source_url'].startswith('https://reg.ttu.edu.tw/')
    assert {'bim','cse'} <= {d['id'] for d in data['departments']}
    assert len(data['departments'])>=8

def test_cse_to_bim_precise_question():
    d=ask('我從資工系轉入事資系，115學年度有哪些規定？')
    assert d['transfer_direction']['from']=='cse'
    assert d['transfer_direction']['to']=='bim'
    assert '從資訊工程學系轉入事業與資訊經營學系' in d['answer']
    assert '依大同大學學生轉系辦法' in d['answer']
    assert 'I1251' not in d['answer']
    assert d['verified_by_school'] is False
    assert any('115' in s['title'] for s in d['sources'])

def test_reverse_direction_uses_cse_requirements():
    d=ask('我從事資系轉入資工系，115學年度需要什麼條件？')
    assert d['transfer_direction']['from']=='bim'
    assert d['transfer_direction']['to']=='cse'
    assert 'I1251' in d['answer']
    assert '面談' in d['answer']

def test_full_names_direction():
    d=ask('我是資訊工程學系學生，想轉到事業與資訊經營學系')
    assert d['transfer_direction']['to']=='bim'
    assert 'I1252' not in d['answer']

def test_colloquial_direction_not_hallucinate():
    for q in ('資工系轉事資系','我要資工系轉事資系','資工系轉入事資系'):
        d=ask(q)
        assert d['transfer_direction']['from']=='cse',q
        assert d['transfer_direction']['to']=='bim',q

def test_unknown_destination_asks_clarification():
    d=ask('我從資工系想轉系')
    assert d['status']=='needs_clarification'
    assert '想轉入哪個學系' in d['answer']
    assert 'I1251' not in d['answer']

def test_wrong_year_never_uses_115_conditions():
    d=ask('114學年度從事資系轉入資工系要怎麼辦？')
    assert d['status']=='needs_clarification'
    assert '不能拿115學年度' in d['answer']
    assert 'I1251' not in d['answer']

def test_old_department_name_clarifies():
    d=ask('從資工系轉到資經系')
    assert d['status']=='needs_clarification'
    assert '舊系名' in d['answer']

def test_deadline_no_invention():
    d=ask('我從資工轉事資系，現在還可以申請嗎？')
    assert '沒有足以確認' in d['answer']
    assert 'I1251' not in d['answer']
