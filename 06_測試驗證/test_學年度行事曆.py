"""115 學年度行事曆：解析（星期核對）、API、日期問答與既有問答不互相干擾。不連外網。"""
import datetime as dt
import importlib

from fastapi.testclient import TestClient

cal = importlib.import_module('02_後端服務.academic_calendar')
m = importlib.import_module('02_後端服務.main')
client = TestClient(m.app)

SAMPLE = """115 星期次 日 一 二 三 四 五 六 月 日 星期 活動事項
115 1 1 8 1 六 115學年度第一學期開始
8 2 2 3 4 5 6 7 8 8 6 四 第一學期選課初選開始
10 1 2 3 10 8~10 四~六 校慶換休與國慶放假
14 6 7 8 9 10 11 12 12 12/28~1/10 一~日 彈性教學週
1 1 1/11~2/26 一~五 116學年度碩士班入學考試報名116學年度碩士在職專班入學考試報名
9 9 9 一 星期寫錯的測試列
"""


def test_parse_dates_years_and_weekday_check():
    events, rejected = cal.parse_calendar_text(SAMPLE, 115)
    titles = {e['title']: e for e in events}
    assert titles['115學年度第一學期開始']['start'] == '2026-08-01'
    assert titles['第一學期選課初選開始']['start'] == '2026-08-06'
    assert titles['校慶換休與國慶放假']['end'] == '2026-10-10'
    flex = titles['彈性教學週']
    assert (flex['start'], flex['end']) == ('2026-12-28', '2027-01-10')  # 跨年
    assert '報名、116學年度' in next(t for t in titles if t.startswith('116學年度碩士班'))
    # 2026/9/9 是星期三，PDF 寫星期一 → 不收錄
    assert rejected == ['9 9 9 一 星期寫錯的測試列'] and '星期寫錯的測試列' not in titles


def test_data_file_every_event_weekday_matches():
    data = cal.load()
    assert data['academic_year'] == 115 and len(data['events']) >= 60
    assert data['source']['page'].startswith('https://reg.ttu.edu.tw/')
    week = '一二三四五六日'
    for e in data['events']:
        s, t = dt.date.fromisoformat(e['start']), dt.date.fromisoformat(e['end'])
        w = e['weekday'].split('~')
        assert week[s.weekday()] == w[0] and week[t.weekday()] == w[-1], e


def test_calendar_api_filters_and_validates():
    r = client.get('/api/official/calendar', params={'start': '2026-12-01', 'end': '2026-12-31'})
    assert r.status_code == 200
    body = r.json()
    assert body['count'] == len(body['items']) > 0
    assert all(e['end'] >= '2026-12-01' and e['start'] <= '2026-12-31' for e in body['items'])
    assert client.get('/api/official/calendar', params={'start': '12/1'}).status_code == 422


def ask(q):
    return client.post('/api/chat', json={'question': q, 'role': 'student', 'context': []}).json()


def test_date_questions_use_official_calendar():
    course = ask('選課時間怎麼查？')
    assert course['evidence_status'] == 'official_calendar' and course['topic'] == 'course'
    assert '選課初選' in course['answer'] and course['sources'][0]['url'].startswith('https://reg.ttu.edu.tw/')
    mid = ask('期中考是什麼時候？')
    assert '115/10/27' in mid['answer'] and '116/4/12' in mid['answer']
    winter = ask('寒假什麼時候開始？')
    assert winter['steps'][0].startswith('寒假開始') and '轉學考' not in winter['answer']
    moon = ask('中秋節有放假嗎？什麼時候')
    assert '中秋節放假' in moon['answer'] and '教師節' not in moon['answer']
    assert '116/5/3' in ask('轉系申請什麼時候？')['answer']
    # 指定其他學年度：不拿 115 學年度行事曆代答
    assert ask('114學年度加退選時間').get('evidence_status') != 'official_calendar'


def test_calendar_does_not_hijack_other_questions():
    docs = ask('我從資工系想轉入事資系，需要準備什麼文件？')
    assert docs['topic'] == 'transfer' and docs.get('evidence_status') != 'official_calendar'
    assert ask('轉系申請書在哪裡下載？').get('evidence_status') != 'official_calendar'
    assert ask('事資系官網在哪裡？')['status'] == 'official_directory'
    assert ask('大同大學有哪些特色？')['topic'] == 'about'
    assert ask('我剩幾學分？')['status'] == 'restricted'
