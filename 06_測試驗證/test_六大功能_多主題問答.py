"""依最終版 PPT 的問答範圍驗收。此題庫驗證主題安全，不代表 98% 精準度。"""
from importlib import import_module
import pytest
from fastapi.testclient import TestClient

m = import_module('02_後端服務.main')
intent = import_module('02_後端服務.intent_router')
client = TestClient(m.app)

@pytest.mark.parametrize('question,topic', [
    ('我想從資工系轉到事資系，需要準備什麼文件？','transfer'),
    ('我從事資系轉入資工系，需要什麼資格？','transfer'),
    ('115學年度轉入資訊工程學系需要什麼條件？','transfer'),
    ('大同大學轉系要怎麼辦？','transfer'),
    ('我要選課','course'),('選課流程在哪看？','course'),
    ('加退選時間怎麼查？','course'),('課程名額滿了怎麼加簽？','course'),
    ('轉系成功後要怎麼選課？','course'),
    ('不要回答轉系，我問的是選課','course'),
    ('註冊須知在哪裡？','registration'),('我要休學','registration'),
    ('畢業學分怎麼查？','graduation'),('學分抵免流程呢？','graduation'),
    ('獎學金怎麼申請？','scholarship'),('助學金申請','scholarship'),
    ('學雜費何時繳？','tuition'),('成績單在哪裡申請？','documents'),
    ('圖書館借書規則','student_life'),('學生宿舍怎麼申請？','student_life'),
    ('學校行政處室去哪找？','administration'),
    ('台北車站到大同大學導航','campus'),
    ('最近籃球比賽誰贏？','unknown'),
])
def test_each_topic_stays_in_own_lane(question, topic):
    assert intent.resolve_intent(question)['topic'] == topic

@pytest.mark.parametrize('question,topic',[
    ('選課時間怎麼查？','course'),
    ('獎學金怎麼申請？','scholarship'),
    ('成績單怎麼申請？','documents'),
    ('115學年度轉入資訊工程學系需要什麼條件？','transfer'),
    ('我從資工系轉到事資系需要什麼文件？','transfer'),
    ('宿舍申請流程','student_life'),
    ('畢業門檻如何查？','graduation'),
    ('註冊須知在哪裡？','registration'),
    ('台北車站到大同大學導航','campus'),
])
def test_api_topic_matches_question_not_transfer_snapshot(question,topic):
    result=client.post('/api/chat',json={'question':question,'role':'student'})
    assert result.status_code==200
    body=result.json()
    assert body['topic']==topic
    assert body['sources']
    if topic != 'transfer':
        assert not any('轉系' in s['title'] for s in body['sources'])
        assert not any('I1251' in body[k] for k in ('answer','summary'))

def test_context_carries_short_followup_only():
    context=[{'question':'我從資工系轉入事資系，115學年度要什麼條件？','topic':'transfer'}]
    r=client.post('/api/chat',json={'question':'那要什麼文件？','role':'student','context':context}).json()
    assert r['topic']=='transfer'
    assert '轉入事業與資訊經營學系' in r['answer']
    n=client.post('/api/chat',json={'question':'那選課流程呢？','role':'student','context':context}).json()
    assert n['topic']=='course'
    assert '選課' in n['answer']
    assert all('轉系' not in x['title'] for x in n['sources'])

def test_wrong_year_not_assumed_current():
    r=client.post('/api/chat',json={'question':'114學年度加退選時間','role':'student'}).json()
    assert r['topic']=='course'
    assert '115 學年度行事曆' not in r['answer']
    assert r.get('verified_by_school') is False

def test_unknown_and_private_do_not_invent():
    assert client.post('/api/chat',json={'question':'今天校內籃球冠軍是誰？'}).json()['status']=='no_evidence'
    assert client.post('/api/chat',json={'question':'我的成績是多少？'}).json()['status']=='restricted'

def test_fixed_cse_bim_direction_documents():
    r=client.post('/api/chat',json={'question':'從資工系轉入事資系，要準備什麼文件？'}).json()
    assert '轉入事業與資訊經營學系' in r['answer']
    assert 'I1251' not in r['answer']
    assert r['transfer_direction']['to']=='bim'

def test_api_knowledge_registry_visible():
    data=client.get('/api/official/knowledge').json()
    assert len(data['items'])>=12
    assert {'course','transfer'} - {x['topic'] for x in data['items']} == {'transfer'} # transfer data held in its own JSON
