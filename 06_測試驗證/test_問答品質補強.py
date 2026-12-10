"""2026-12-08 題庫評測後的修正：相對日期、跨學年度、標題相關性、重點摘錄、清單題、開放時間。不連外網。"""
import datetime as dt
import importlib

from fastapi.testclient import TestClient

cal = importlib.import_module('02_後端服務.academic_calendar')
m = importlib.import_module('02_後端服務.main')
client = TestClient(m.app)


def ask(q, role='student'):
    r = client.post('/api/chat', json={'question': q, 'role': role, 'context': []})
    assert r.status_code == 200
    return r.json()


def test_relative_day_uses_calendar_not_whole_year(monkeypatch):
    # 115/9/24（四）的明天是中秋節放假
    monkeypatch.setattr(cal, '_today', lambda: dt.date(2026, 9, 24))
    d = ask('明天是否全校放假')
    assert d['evidence_status'] == 'official_calendar'
    assert '115/9/25' in d['answer'] and '中秋' in d['answer']
    assert '國慶' not in d['answer'] and '教師節' not in d['answer']
    assert '颱風' in d['tip']
    # 一般上課日：誠實說行事曆沒有記載放假
    monkeypatch.setattr(cal, '_today', lambda: dt.date(2026, 12, 8))
    d = ask('明天要上課嗎')
    assert '115/12/9' in d['answer'] and '沒有記載放假' in d['answer']


def test_relative_week_holiday_ignores_transfer_exam_signup(monkeypatch):
    monkeypatch.setattr(cal, '_today', lambda: dt.date(2026, 12, 8))
    d = ask('下週有放假嗎')
    assert '轉學考' not in d['answer'] and '沒有記載放假' in d['answer']


def test_relative_date_outside_calendar_not_answered(monkeypatch):
    monkeypatch.setattr(cal, '_today', lambda: dt.date(2030, 1, 1))
    assert ask('明天放假嗎').get('evidence_status') != 'official_calendar'


def test_cross_year_question_does_not_cite_unrelated_news():
    d = ask('114學年度的修業規定可用在115學年度嗎')
    assert d['status'] == 'needs_clarification' and d['evidence_status'] == 'year_mismatch'
    assert '不能自行互相套用' in d['answer']
    assert all('合併' not in s['title'] for s in d['sources'])


def test_title_relevance_ignores_years_and_broad_topic_words():
    assert not m._title_relevant('114學年度修業規定', '【招生公告】114學年度起兩系合併')
    assert not m._title_relevant('畢業門檻為何', '115學年度第1學期辦理畢業離校注意事項')
    assert m._title_relevant('畢業離校要辦什麼', '115學年度第1學期辦理畢業離校注意事項')


def test_graduation_threshold_not_answered_with_leaving_notice():
    for q in ('115學年度畢業門檻為何', '英文畢業門檻怎麼查'):
        d = ask(q)
        assert d['topic'] == 'graduation'
        assert all('離校' not in s['title'] for s in d['sources'])


def test_focused_excerpt_picks_matching_part_and_drops_amendment_history():
    text = ('某某獎學金實施要點 民國94年7月26日 行政會議通過 民國97年6月5日 行政會議修訂通過 '
            + '一、本校為鼓勵同學特設立本獎學金。' * 12 + ' 五、申請資格：前學期學業成績平均達六十分。六、應繳資料：申請表。')
    out = m.focused_excerpt('獎學金的申請資格', text, 'student', limit=80, title='某某獎學金實施要點')
    assert '申請資格' in out and '行政會議' not in out


def test_library_borrow_card():
    d = ask('圖書館借閱期限是幾天')
    assert d['evidence_status'] == 'web_review_summary'
    assert '大學生可借 10 冊、期限一個月' in d['answer']
    assert d['sources'][0]['url'].startswith('https://library.ttu.edu.tw/')


def test_listing_question_lists_documents_not_one_excerpt(monkeypatch):
    docs = [{'id': str(i), 'title': t, 'url': f'https://activity.ttu.edu.tw/p/{i}.php', 'source': '課外活動組',
             'source_code': 'X', 'label': '', 'date': None, 'summary': '', 'text': '本校學士班學生適用。' * 20}
            for i, t in enumerate(['品學兼優獎學金實施要點', '考取證照獎學金實施要點', '【恭賀】某同學榮獲獎學金'])]
    d = m.answer_from_sources('學校的獎學金有哪些', docs, 'student')
    assert d['evidence_status'] == 'body_list'
    assert '品學兼優' in d['answer'] and '考取證照' in d['answer'] and '恭賀' not in d['answer']


def test_hours_question_without_indexed_page_stays_honest():
    d = ask('教務處開放時間')
    assert d['status'] == 'official_directory' and '不提供可能過期的時間' in d['answer']


def test_password_question_points_to_information_service_unit():
    d = ask('校務系統忘記密碼怎麼辦')
    assert d['status'] == 'no_evidence'
    assert d['sources'] and d['sources'][0]['url'] == 'https://olis.ttu.edu.tw/'
    assert '資訊服務' in d['answer']
