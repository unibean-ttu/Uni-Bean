"""學年度行事曆：解析大同大學註冊課務組公告的行事曆 PDF → 結構化日程，提供 API 查詢與日期問答。

資料來源：註冊課務組「115學年度行事曆」公告頁所附 PDF（定稿 115.6.1）。
每一筆日程都以「日期推算的星期」核對 PDF 上的星期欄，不一致就不收錄，避免解析錯誤變成錯誤日期。
行事曆若有變動以學校最新公告為準；本模組不推測未公告的日期。
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / '04_爬蟲與同步' / '08_學年度行事曆_結構化.json'
OFFICIAL_PAGE = 'https://reg.ttu.edu.tw/p/405-1032-42221,c910.php'
WEEK = '一二三四五六日'  # date.weekday()：星期一＝0

# 「月 日 星期 活動事項」位於每行最右側；左側是月曆格的數字。
_LINE = re.compile(r'^(?:.*\s)?(\d{1,2}) (\d{1,2}/\d{1,2}~\d{1,2}/\d{1,2}|\d{1,2}~\d{1,2}|\d{1,2}) '
                   r'([一二三四五六日](?:~[一二三四五六日])?) (\S.*)$')


def _year(academic_year: int, month: int) -> int:
    # 學年度從 8 月開始：115 學年度＝2026/8 ~ 2027/7
    return academic_year + 1911 + (0 if month >= 8 else 1)


def _category(title: str) -> str:
    rules = [('holiday', r'放假|補假|換休'), ('exam', r'考試|考週|轉學考'), ('course', r'選課|加退選|退選|預警'),
             ('registration', r'註冊|繳費'), ('term', r'開學|學期開始|學期結束|寒假|暑假|彈性教學'),
             ('application', r'申請|報名|截止|繳交'), ('ceremony', r'典禮|校慶|大會|座談|發表會|輔導')]
    for name, pattern in rules:
        if re.search(pattern, title):
            return name
    return 'event'


def parse_calendar_text(text: str, academic_year: int = 115) -> tuple[list[dict[str, Any]], list[str]]:
    """回傳 (日程, 無法核對的行)。只收錄星期與日期一致的項目。"""
    events: list[dict[str, Any]] = []
    rejected: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        m = _LINE.match(line)
        if not m:
            continue
        month, span, week, title = int(m[1]), m[2], m[3], m[4].strip()
        # PDF 同一格的兩個項目會黏在一起（…報名116學年度…），補上頓號
        title = re.sub(r'(報名|考試)(?=\d{3}學年度)', r'\1、', title)
        if not 1 <= month <= 12:
            continue
        try:
            if '/' in span:  # 10/12~11/9、12/28~1/10
                a, b = span.split('~')
                sm, sd = map(int, a.split('/'))
                em, ed = map(int, b.split('/'))
            elif '~' in span:
                sm, em = month, month
                sd, ed = map(int, span.split('~'))
            else:
                sm = em = month
                sd = ed = int(span)
            start = dt.date(_year(academic_year, sm), sm, sd)
            end = dt.date(_year(academic_year, em), em, ed)
        except ValueError:
            rejected.append(line)
            continue
        weeks = week.split('~')
        if WEEK[start.weekday()] != weeks[0] or WEEK[end.weekday()] != weeks[-1] or end < start:
            rejected.append(line)
            continue
        events.append({'title': title, 'start': start.isoformat(), 'end': end.isoformat(),
                       'weekday': week, 'category': _category(title),
                       'semester': 1 if start < dt.date(academic_year + 1912, 2, 1) else 2})
    events.sort(key=lambda e: (e['start'], e['end']))
    for i, e in enumerate(events, 1):
        e['id'] = f'AC{academic_year}-{i:03d}'
    return events, rejected


def load() -> dict[str, Any]:
    try:
        return json.loads(DATA_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'events': []}


CALENDAR = load()


def reload() -> None:
    global CALENDAR
    CALENDAR = load()


def events(start: str | None = None, end: str | None = None, q: str | None = None) -> list[dict[str, Any]]:
    out = []
    for e in CALENDAR.get('events', []):
        if start and e['end'] < start:
            continue
        if end and e['start'] > end:
            continue
        if q and q not in e['title']:
            continue
        out.append(e)
    return out


def source() -> dict[str, Any]:
    meta = CALENDAR.get('source', {})
    return {'title': meta.get('title', '大同大學115學年度行事曆'), 'url': meta.get('page', OFFICIAL_PAGE),
            'unit': '註冊課務組', 'date': meta.get('version_date'),
            'excerpt': meta.get('note', '行事曆各項活動時間若有變動，將公告於學校網站。')}


# ---------- 日期問答 ----------
_TIME_INTENT = re.compile(r'什麼時候|甚麼時候|何時|哪天|哪一天|幾號|幾月|日期|時間|期間|截止|開始|結束|放假|放幾天|行事曆|哪幾天|多久')
# 問題關鍵字 → 行事曆標題比對
_TOPICS = [
    (r'選課|初選', r'選課初選|加退選'), (r'加退選', r'加退選'), (r'退選', r'退選'),
    (r'期中考', r'期中考週'), (r'期末考|學期考試', r'期末考週'), (r'開學|上課開始', r'開學日'),
    (r'寒假', r'寒假'), (r'暑假', r'暑假'), (r'註冊|繳費|學雜費', r'註冊繳費'), (r'休學', r'休學申請截止'),
    (r'轉系', r'轉系申請'), (r'畢業典禮', r'畢業典禮'), (r'校慶|運動會', r'校慶'), (r'春節|過年|年假|除夕', r'春節'),
    (r'中秋', r'中秋'), (r'國慶', r'國慶'), (r'元旦', r'元旦'), (r'清明|婦幼|兒童節', r'清明'), (r'端午', r'端午'),
    (r'教師節', r'教師節'), (r'期中預警', r'期中預警'), (r'轉學考', r'轉學考'), (r'彈性教學', r'彈性教學'),
    (r'成績', r'送交學期總成績'), (r'學位考試', r'學位考試截止'), (r'新生', r'新生'),
    (r'學期(?:什麼時候|何時|幾號)?(?:開始|結束)|學期起訖', r'學期開始|學期結束'),
    (r'連假|國定假日|放假|補假', r'放假|補假'),
]
_EXCLUDE = re.compile(r'文件|準備|資格|條件|申請書|下載|表單|流程|怎麼辦理|規定')


def _fmt(d: str) -> str:
    y, m, day = map(int, d.split('-'))
    return f'{y - 1911}/{m}/{day}'


def _when(e: dict[str, Any]) -> str:
    w = e['weekday'].split('~')
    if e['start'] == e['end']:
        return f"{_fmt(e['start'])}（{w[0]}）"
    return f"{_fmt(e['start'])}（{w[0]}）～{_fmt(e['end'])}（{w[-1]}）"


def _today() -> dt.date:
    """台灣日期（測試可替換）。"""
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()


_RELATIVE = re.compile(r'今天|今日|明天|明日|後天|這週|這周|本週|本周|這禮拜|下週|下周|下禮拜|這個?週末|這個?周末')
_RELATIVE_ASK = re.compile(r'放假|放不放|停課|上課|上班|活動|行事曆|考試|有什麼|有沒有事|補假|連假')


def _relative_range(q: str, today: dt.date) -> tuple[dt.date, dt.date, str] | None:
    monday = today - dt.timedelta(days=today.weekday())
    if re.search(r'後天', q):
        d = today + dt.timedelta(days=2); return d, d, '後天'
    if re.search(r'明天|明日', q):
        d = today + dt.timedelta(days=1); return d, d, '明天'
    if re.search(r'今天|今日', q):
        return today, today, '今天'
    if re.search(r'週末|周末', q):
        sat = monday + dt.timedelta(days=5); return sat, sat + dt.timedelta(days=1), '這個週末'
    if re.search(r'下週|下周|下禮拜', q):
        m = monday + dt.timedelta(days=7); return m, m + dt.timedelta(days=6), '下週'
    if re.search(r'這週|這周|本週|本周|這禮拜', q):
        return monday, monday + dt.timedelta(days=6), '本週'
    return None


def _iso_roc(d: dt.date) -> str:
    return f'{d.year - 1911}/{d.month}/{d.day}（{WEEK[d.weekday()]}）'


def relative_answer(question: str, role: str) -> dict[str, Any] | None:
    """「明天放假嗎？」「這週有什麼活動？」：以本機日期換算後查行事曆。"""
    q = str(question)
    if not (_RELATIVE.search(q) and _RELATIVE_ASK.search(q)):
        return None
    today = _today()
    found = _relative_range(q, today)
    events_all = CALENDAR.get('events', [])
    if not found or not events_all:
        return None
    start, end, label = found
    first, last = events_all[0]['start'], max(e['end'] for e in events_all)
    if end.isoformat() < first or start.isoformat() > last:
        return None  # 超出本學年度行事曆範圍，不代答
    hits = [e for e in events(start.isoformat(), end.isoformat())]
    # 跨好幾週的長期程（例如彈性教學週、碩士班報名）只在問活動時列出；問放假只看放假類。
    asks_off = bool(re.search(r'放假|放不放|停課|上課|上班|補假|連假', q))
    if asks_off:
        hits = [e for e in hits if e['category'] == 'holiday' or
                (re.search(r'寒假|暑假|彈性教學', e['title']) and not re.search(r'轉學考|報名|招生', e['title']))]
    span = _iso_roc(start) if start == end else f'{_iso_roc(start)}～{_iso_roc(end)}'
    ay = CALENDAR.get('academic_year', 115)
    if hits:
        lines = [f"{e['title']}：{_when(e)}" for e in hits[:8]]
        head = f'{label}是 {span}。依 {ay} 學年度行事曆，這段期間有：' + '；'.join(lines[:3]) + ('。' if len(lines) <= 3 else '等。')
    else:
        lines = []
        what = '放假' if asks_off else '活動'
        head = f'{label}是 {span}。{ay} 學年度行事曆在這段期間沒有記載{what}項目' + ('，依行事曆為正常上課日。' if asks_off and start.weekday() < 5 and start == end else '。')
    src = source()
    tip = '日期以本機系統日期換算。颱風、天災等臨時停班停課不在行事曆內，請以政府及學校即時公告為準。'
    brief = (f'{label}（{span}）行事曆沒有記載{"放假" if asks_off else "活動"}。' if not hits
             else f'{label}（{span}）：' + '；'.join(lines[:2]) + '。')
    return {'answer': head, 'summary': head, 'steps': lines,
            'brief_summary': brief,
            'brief_notice': '颱風等臨時停課，以政府及學校即時公告為準。' if asks_off else '',
            'next': ['期末考是什麼時候？', '寒假什麼時候開始？', '下週有什麼活動？'],
            'sources': [src], 'status': 'official_retrieval', 'evidence_status': 'official_calendar',
            'tip': tip, 'verified_by_school': False, 'role': role,
            'calendar_events': [e['id'] for e in hits], 'date_range': [start.isoformat(), end.isoformat()]}


def _event_semester(event: dict[str, Any]) -> int:
    # 下學期初選可在一月開始，不能只用活動日期推定它屬於上學期。
    if re.search(r'第二學期|下學期', event['title']):
        return 2
    if re.search(r'第一學期|上學期', event['title']):
        return 1
    return event['semester']


def _brief_dates(question: str, hits: list[dict[str, Any]]) -> dict[str, Any]:
    """先回答指定／目前學期；全年資料仍留在完整說明，不混成一長段。"""
    ay = CALENDAR.get('academic_year', 115)
    today = _today()
    periods = re.findall(r'第一學期|第二學期|上學期|下學期|本學期|這學期', question)
    current = 1 if dt.date(ay + 1911, 8, 1) <= today < dt.date(ay + 1912, 2, 1) else (
        2 if dt.date(ay + 1912, 2, 1) <= today <= dt.date(ay + 1912, 7, 31) else None)
    wanted = (1 if periods[-1] in ('第一學期', '上學期') else 2) if periods and periods[-1] not in ('本學期', '這學期') else current
    all_year = bool(re.search(r'全年|整學年|兩學期|上下學期|所有學期', question))
    selected = [e for e in hits if _event_semester(e) == wanted] if wanted and not all_year else hits
    selected = selected or hits
    if re.search(r'下次|下一次|接下來', question):
        upcoming = [e for e in hits if e['end'] >= today.isoformat()]
        selected = upcoming[:1] or selected
    same_semester = len({_event_semester(e) for e in selected}) == 1
    scope = f'{ay}學年度{"上" if _event_semester(selected[0]) == 1 else "下"}學期' if same_semester else f'{ay}學年度'
    if (not periods and not all_year and re.search(r'選課|初選|加退選', question)
            and current and all(e['end'] < today.isoformat() for e in selected)):
        return {'brief_summary': f'{scope}的選課時段已結束。', 'brief_points': []}
    lines = []
    for e in selected[:3]:
        name = re.sub(r'^(?:\d{3}學年度)?第[一二]學期', '', e['title'])
        name = name.replace('(學士班、碩士班、博士班及碩士在職專班)', '')
        lines.append(f'{name}：{_when(e)}')
    if len(lines) == 1:
        return {'brief_summary': f'{scope}，{lines[0]}。', 'brief_points': []}
    return {'brief_summary': f'{scope}的相關時程：', 'brief_points': lines}


def calendar_answer(question: str, role: str, topic: str | None = None) -> dict[str, Any] | None:
    """問題同時含「日期意圖」與行事曆主題時，直接以官方行事曆回答；否則回傳 None。"""
    q = str(question)
    if not CALENDAR.get('events'):
        return None
    relative = relative_answer(q, role)
    if relative:
        return relative
    if _RELATIVE.search(q) and _RELATIVE_ASK.search(q):
        return None  # 問的是特定日子但超出本學年度行事曆：不拿整年的假日清單代答
    if not _TIME_INTENT.search(q):
        return None
    # 轉系／休學等問「要準備什麼、怎麼辦」時交給原本的規章流程
    if _EXCLUDE.search(q) and not re.search(r'什麼時候|何時|日期|幾號|截止|時間|時程', q):
        return None
    specific = [title for ask, title in _TOPICS[:-1] if re.search(ask, q)]
    # 問到具體節日或主題時，不再套用泛用的「放假」比對
    # 指定了其他學年度（例如 114 學年度）：手上只有本學年度行事曆，不拿來代答
    asked_years = {int(y) for y in re.findall(r'(\d{3})\s*學年', q)}
    if asked_years and asked_years != {CALENDAR.get('academic_year', 115)}:
        return None
    patterns = specific or [title for ask, title in _TOPICS[-1:] if re.search(ask, q)]
    if not patterns:
        return None
    pattern = '|'.join(patterns)
    hits = [e for e in CALENDAR['events'] if re.search(pattern, e['title'])]
    # 轉學考、碩博士班、研究計畫等項目只在問題提到時才列出
    for extra in (r'轉學考', r'碩士|博士', r'基礎案|產學'):
        if not re.search(extra, q):
            hits = [e for e in hits if not re.search(extra, e['title'])] or hits
    # 問「開始／結束」時，標題含相同字的項目排前面
    for word in ('開始', '結束', '截止'):
        if word in q:
            hits.sort(key=lambda e: word not in e['title'])
            break
    periods = re.findall(r'第一學期|第二學期|上學期|下學期', q)
    if periods and periods[-1] in ('第一學期', '上學期'):
        hits = [e for e in hits if _event_semester(e) == 1]
    elif periods:
        hits = [e for e in hits if _event_semester(e) == 2]
    if not hits:
        return None
    hits = hits[:10]
    ay = CALENDAR.get('academic_year', 115)
    lines = [f"{e['title']}：{_when(e)}" for e in hits]
    summary = f'依大同大學 {ay} 學年度行事曆（註冊課務組公告），' + '；'.join(lines[:3]) + ('。' if len(lines) <= 3 else '等。')
    src = source()
    tip = f'日期取自 {ay} 學年度行事曆定稿（民國年／月／日）；若學校另有公告異動，以最新公告為準。'
    if any('轉系' in e['title'] for e in hits):
        tip += '各學系的轉系審查與附件期程，以註冊課務組當年度轉系公告為準。'
    return {'answer': summary, 'summary': summary,
            **_brief_dates(q, hits),
            'steps': lines,
            'next': ['期中考是什麼時候？', '寒假什麼時候開始？', '休學申請截止日是哪天？'],
            'sources': [src], 'status': 'official_retrieval', 'evidence_status': 'official_calendar',
            'tip': tip,
            'verified_by_school': False, 'role': role, 'calendar_events': [e['id'] for e in hits]}
