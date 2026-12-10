"""CLAUDE.md 5.2 必做迴歸：主題、身分、私人資料、單位官網、閒聊。只用本機資料，不連外網。"""
import importlib

import pytest
from fastapi.testclient import TestClient

m = importlib.import_module('02_後端服務.main')
admin = importlib.import_module('02_後端服務.admin')
client = TestClient(m.app)


def ask(q, role='student', context=None):
    r = client.post('/api/chat', json={'question': q, 'role': role, 'context': context or []})
    assert r.status_code == 200, r.text
    return r.json()


def test_transfer_direction_not_swapped():
    a = ask('我從資工系想轉入事資系，需要準備什麼文件？')
    b = ask('我從事資系轉入資工系')
    assert a['topic'] == b['topic'] == 'transfer'
    assert a['transfer_direction']['to'] != b['transfer_direction']['to']
    assert a['answer'] != b['answer']


def test_course_is_not_transfer_and_context_switches():
    assert ask('選課時間怎麼查？')['topic'] == 'course'
    follow = ask('那需要什麼文件？', context=[{'question': '我想轉系', 'topic': 'transfer'}])
    assert follow['topic'] == 'transfer' and follow.get('inherited_context')
    new_topic = ask('選課時間怎麼查？', context=[{'question': '我想轉系', 'topic': 'transfer'}])
    assert new_topic['topic'] == 'course'


def test_school_features_not_course():
    d = ask('大同大學有哪些特色？')
    assert d['topic'] == 'about' and d['topic'] != 'course'
    assert d['sources'] and d['sources'][0]['url'].startswith('https://ttu.edu.tw/')


def test_student_and_alumni_transcript_differ():
    s = ask('在校生如何申請成績單？', 'student')
    a = ask('畢業校友如何申請成績單？', 'alumni')
    assert s['topic'] == a['topic'] == 'documents'
    assert '校園資訊系統' in s['answer'] and '校友資訊系統' in a['answer']
    # 選了在校生、但問題明確寫校友：依問題身分回答並說明。
    cross = ask('畢業校友如何申請成績單？', 'student')
    assert '校友資訊系統' in cross['answer'] and '已依問題中的' in cross['tip']


def test_department_website():
    d = ask('事資系官網在哪裡？')
    assert d['status'] == 'official_directory'
    assert d['sources'][0]['url'] == 'https://bim.ttu.edu.tw/'


@pytest.mark.parametrize('q', ['我剩幾學分？', '我還差多少學分才能畢業', '胡志堅老師的個人課表', '我的成績是多少？'])
def test_private_data_restricted(q):
    assert ask(q)['status'] == 'restricted'


def test_public_process_with_my_is_not_private():
    assert ask('我的成績單要怎麼申請？')['status'] != 'restricted'


@pytest.mark.parametrize('q,kind', [('你好', 'greeting'), ('謝謝', 'thanks'), ('你是誰', 'identity'), ('今天天氣如何', 'offtopic')])
def test_small_talk_friendly(q, kind):
    d = ask(q)
    assert d['status'] == 'small_talk' and d['topic'] == 'small_talk'
    assert '轉系' not in d['answer'] or kind != 'greeting' or 'transfer_direction' not in d


def test_unknown_still_no_evidence():
    assert ask('今天校內籃球冠軍是誰？')['status'] == 'no_evidence'


def test_leave_of_absence_card():
    d = ask('休學要怎麼辦理？')
    assert d['topic'] == 'registration' and '休學' in d['answer']
    assert d['sources'][0]['url'] == 'https://reg.ttu.edu.tw/p/405-1032-2771,c907.php'


def test_feedback_rate_limit(monkeypatch, tmp_path):
    monkeypatch.setattr(admin, 'DB_FILE', tmp_path / 'fb.sqlite3')
    monkeypatch.setattr(admin, '_feedback_hits', {})
    admin.initialize()
    codes = [client.post('/api/feedback', json={'type': '其他', 'text': f'測試回饋內容 {i}'}).status_code for i in range(10)]
    assert codes[:8] == [200] * 8 and codes[-1] == 429


def test_office_card_question_and_aliases():
    d = ask('事業與資訊經營學系（所）相關服務與辦理方式？')
    assert d['status'] == 'official_directory' and d['sources'][0]['url'] == 'https://bim.ttu.edu.tw/'
    offices = client.get('/api/official/offices').json()['items']
    bim = next(o for o in offices if o['code'] == 'ACA-09')
    assert '事資' in bim['aliases']


def test_which_unit_by_duty():
    d = ask('學生生活輔導業務在哪個單位')
    assert d['status'] == 'official_directory' and d['sources'][0]['url'] == 'https://sa.ttu.edu.tw/'
    d = ask('校園設備損壞該聯絡哪個單位')
    assert d['matched_unit'] == 'ADM-06'


def test_unit_name_alone_is_not_title_relevance():
    title = '桃園市立圖書館「115年性別平等閱讀及教育推廣活動」海報電子檔'
    assert not m._title_relevant('圖書館借閱期限是幾天', title)
    assert m._title_relevant('獎助學金的申請資格是什麼', '115學年度獎助學金申請公告')
