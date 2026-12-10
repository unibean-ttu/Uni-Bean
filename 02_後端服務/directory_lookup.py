"""Uni-Bean v1.0：「某單位官網在哪裡」類問題，直接從 50 筆官方入口清單回答。

資料來源只有 04_爬蟲與同步 的入口 JSON（registry），不另外編造網址或電話。
入口清單 ≠ 已擷取的規章全文；回覆會清楚說明只提供官方入口。
"""
from __future__ import annotations

import re

# 常見簡稱 → 入口代碼。只放有把握的對應；舊系名保留 legacy 提醒。
ALIASES = {
    'ADM-01': ['校長室'],
    'ADM-02': ['教務處'],
    'ADM-03': ['研發處', '研究發展處'],
    'ADM-04': ['學務處', '學生事務處'],
    'ADM-05': ['圖書館', '圖資處', '圖書資訊處'],
    'ADM-06': ['總務處'],
    'ADM-07': ['國際處', '國際暨兩岸事務處'],
    'ADM-08': ['秘書室', '公關中心'],
    'ADM-09': ['體育室', '體育館'],
    'ADM-10': ['人事室'],
    'ADM-11': ['軍訓室'],
    'ADM-12': ['推廣教育中心', '推廣中心'],
    'ADM-13': ['會計室'],
    'ADM-14': ['環安衛中心', '環安中心'],
    'ADM-15': ['校務研究辦公室'],
    'ADM-16': ['性平會', '性別平等教育委員會'],
    'ADM-17': ['校友會'],
    'ACA-01': ['工程學院', '工學院'],
    'ACA-02': ['機材系', '機械系', '機械與材料工程'],
    'ACA-03': ['化生系', '化工系', '化學工程與生物科技'],
    'ACA-04': ['大一不分系', '工程學院學士班'],
    'ACA-05': ['電機系', '電機工程'],
    'ACA-06': ['資工系', '資工', '資訊工程'],
    'ACA-08': ['經營學院'],
    'ACA-09': ['事資系', '事資', '事業與資訊經營'],
    'ACA-10': ['事經系', '事業經營學系'],
    'ACA-11': ['資經系', '資經', '資訊經營學系'],
    'ACA-12': ['設計學院'],
    'ACA-13': ['工設系', '工業設計'],
    'ACA-14': ['數媒系', '媒體設計系', '數位媒體設計'],
    'ACA-15': ['設計科學研究所', '設科所'],
    'ACA-16': ['國際學院'],
    'ACA-17': ['應外系', '應用外語'],
    'ACA-18': ['通識中心', '通識教育中心'],
    'ACA-19': ['造物中心', '造物教育實踐中心'],
    'SVC-06': ['註冊組', '註冊課務組'],
    'SVC-07': ['課務組'],
    'SVC-08': ['宿舍', '學生宿舍', '住宿組'],
}
_STRONG_WORDS = re.compile(r'官網|網站|網址|網頁|首頁|連結|相關服務')
_WEAK_WORDS = re.compile(r'在哪裡|在哪|哪裡找|位置|電話|聯絡|分機|信箱|開放時間|辦公時間|上班時間')
# 「註冊組在哪裡申請成績單」問的是申辦流程，交給主題知識處理。
_PROCESS_WORDS = re.compile(r'申請|辦理|下載|繳|規定|條件|資格|流程|手續|文件|轉系|轉入')


_WHICH_UNIT = re.compile(r'哪個單位|哪一個單位|哪個處室|哪個辦公室|哪個組|找哪|找誰|聯絡誰|聯絡哪|向哪|負責單位|承辦單位|主管單位')
# 只是把入口清單「業務範圍」換成學生常用說法，不新增清單沒有的業務。
DUTY_WORDS = {
    'ADM-02': ['學籍', '選課', '成績', '修業'],
    'ADM-04': ['生活輔導', '輔導', '獎助', '學生生活'],
    'ADM-05': ['圖書', '借閱', '借書', '數位資源', '資訊服務', '校園網路', '無線網路', '密碼'],
    'ADM-06': ['校園環境', '場地', '設備', '損壞', '維修', '維護'],
    'ADM-07': ['國際交流', '交換', '境外'],
    'ADM-09': ['體育', '運動'],
    'ADM-11': ['兵役', '校園安全'],
    'ADM-14': ['環境保護', '衛生'],
    'ADM-16': ['性別平等', '性平'],
    'SVC-08': ['宿舍', '住宿'],
}


def _plain(name: str) -> str:
    return re.sub(r'[（(].*?[)）]', '', name)


def unit_names_in(question: str, offices: list[dict]) -> list[str]:
    """問題中出現的單位名稱或簡稱（供檢索判斷：只共用單位名稱不代表文件相關）。"""
    q = re.sub(r'\s+', '', str(question))
    names = [n for code_names in ALIASES.values() for n in code_names]
    names += [_plain(o['name']) for o in offices if len(_plain(o['name'])) >= 3]
    return [n for n in names if n in q]


def unit_by_duty(question: str, offices: list[dict]):
    """「X 要找哪個單位？」：以入口清單的業務範圍比對，回傳 (office, 命中詞)。"""
    q = re.sub(r'\s+', '', str(question))
    if not _WHICH_UNIT.search(q):
        return None
    by_code = {o['code']: o for o in offices}
    best = None
    for code, words in DUTY_WORDS.items():
        if code not in by_code:
            continue
        hits = [w for w in words if w in q]
        if hits and (best is None or len(''.join(hits)) > len(''.join(best[1]))):
            best = (by_code[code], hits)
    return best


def unit_hint(question: str, offices: list[dict]):
    """問題提到特定單位但查無證據時，提供該單位官方入口作為下一步。"""
    q = re.sub(r'\s+', '', str(question))
    by_code = {o['code']: o for o in offices}
    for code, names in sorted(ALIASES.items(), key=lambda kv: -max(len(n) for n in kv[1])):
        if code in by_code and any(n in q for n in names):
            return by_code[code]
    for code, words in DUTY_WORDS.items():
        if code in by_code and any(w in q for w in words if len(w) >= 2 and w not in ('成績', '選課', '修業', '學籍')):
            return by_code[code]
    return None


def duty_answer(question: str, offices: list[dict], role: str):
    found = unit_by_duty(question, offices)
    if not found:
        return None
    office, hits = found
    name, url = office['name'], office['url']
    desc = str(office.get('desc') or '').strip().rstrip('。')
    message = (f'依 Uni-Bean 官方入口清單記載的業務範圍（{desc}），「{"、".join(hits)}」相關事項可先洽「{name}」，'
               f'官方網站：{url} 。實際承辦組別與聯絡方式請以該單位官網或學校聯絡窗口頁面為準。')
    return {'answer': message, 'summary': message,
            'steps': [f'開啟「{name}」官方網站，查看組別與業務說明。',
                      '需要電話或分機時，查詢學校行政單位與學術單位聯絡窗口頁面。'],
            'next': [f'{_plain(name)}官網在哪裡？'],
            'sources': [{'title': f'{name}官方網站', 'url': url, 'unit': name, 'date': None, 'excerpt': desc},
                        {'title': '行政單位與學術單位聯絡窗口', 'url': 'https://telmail.ttu.edu.tw/',
                         'unit': '大同大學', 'date': None, 'excerpt': '學校公開的聯絡窗口查詢入口。'}],
            'status': 'official_directory', 'evidence_status': 'official_directory',
            'tip': '單位對應依入口清單的業務範圍推斷，不是校方核定的承辦窗口；請以官網為準。',
            'verified_by_school': False, 'role': role, 'topic': 'administration',
            'topic_label': '行政申辦', 'matched_unit': office['code']}


def match_unit(question: str, offices: list[dict]):
    """回傳 (office, alias)；只在問題明確詢問網站／聯絡／位置時觸發。"""
    q = re.sub(r'\s+', '', str(question))
    if not (_STRONG_WORDS.search(q) or (_WEAK_WORDS.search(q) and not _PROCESS_WORDS.search(q))):
        return None
    return named_unit(question, offices)


def named_unit(question: str, offices: list[dict]):
    """辨識問題中的單位名稱，供檢索範圍使用，不限定問題必須詢問官網。"""
    q = re.sub(r'\s+', '', str(question))
    by_code = {o['code']: o for o in offices}
    choices = []
    for code, names in ALIASES.items():
        if code in by_code:
            choices.extend((name, by_code[code]) for name in names)
    # 完整單位名稱也可直接比對（例如「工業設計學系（所）」→ 去掉括號）。
    for office in offices:
        plain = re.sub(r'[（(].*?[)）]', '', office['name'])
        if len(plain) >= 3:
            choices.append((plain, office))
    choices.sort(key=lambda c: len(c[0]), reverse=True)
    for alias, office in choices:
        if alias in q:
            return office, alias
    return None


def directory_answer(question: str, offices: list[dict], role: str):
    found = match_unit(question, offices)
    if not found:
        return duty_answer(question, offices, role)
    office, alias = found
    url = office['url']
    name = office['name']
    asks_hours = bool(re.search(r'開放時間|辦公時間|上班時間', question))
    asks_contact = bool(re.search(r'電話|聯絡|分機|信箱', question))
    message = f'「{name}」的官方網站是 {url} 。'
    if office.get('legacy'):
        message += '這是舊系所名稱的網站，請確認你的入學年度是否適用；新生請以現行系所為準。'
    if asks_hours:
        message += '目前資料庫沒有該單位開放時間的全文，不提供可能過期的時間；請在官網公告或聯絡資訊確認。'
    elif asks_contact:
        message += '聯絡電話與分機以官網或學校「聯絡窗口」頁面為準，系統不自行提供可能過期的號碼。'
    elif office.get('desc'):
        desc = str(office['desc']).strip().rstrip('。')
        message += f'入口清單記載的業務範圍：{desc}。'
    steps = [f'開啟「{name}」官方網站。']
    if asks_contact:
        steps.append('需要聯絡窗口時，也可查詢學校行政單位與學術單位聯絡窗口頁面。')
    steps.append('也可在 Uni-Bean「行政資訊」頁搜尋其他單位入口。')
    source = {'title': f'{name}官方網站', 'url': url, 'unit': name, 'date': None,
              'excerpt': str(office.get('desc') or '')[:240]}
    sources = [source]
    if asks_contact:
        sources.append({'title': '行政單位與學術單位聯絡窗口', 'url': 'https://telmail.ttu.edu.tw/',
                        'unit': '大同大學', 'date': None, 'excerpt': '學校公開的聯絡窗口查詢入口。'})
    return {'answer': message, 'summary': message, 'steps': steps,
            'next': ['教務處官網在哪裡？', '註冊組的網站是哪個？'],
            'sources': sources, 'status': 'official_directory', 'evidence_status': 'official_directory',
            'tip': '單位入口來自 Uni-Bean 維護的官方網址清單；入口不等於已擷取該單位全部規定，也不代表校方核定。',
            'verified_by_school': False, 'role': role, 'topic': 'administration',
            'topic_label': '行政申辦', 'matched_unit': office['code']}
