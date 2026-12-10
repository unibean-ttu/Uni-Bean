"""從已有證據選取短句；保留完整條件，不在字數上限處截斷規定。"""
from __future__ import annotations

import re


_FOCUS = (
    (r'英文.*(?:門檻|檢定|要求)|英檢.*(?:幾分|標準)', r'多益|全民英檢|TOEIC|TOEFL|IELTS'),
    (r'資格|條件|對象|誰能|誰可以', r'資格|條件|對象|適用|限|不得|須為'),
    (r'文件|資料|準備|附件|證件', r'文件|申請書|成績單|檢附|備妥|證件|同意書'),
    (r'期限|截止|何時|什麼時候|日期', r'期限|截止|之前|以前|提出|日期'),
    (r'費用|多少錢|金額|補助多少', r'費用|金額|每學期|元|收費|補貼'),
    (r'幾年|多久|幾天|期限', r'期限|累計|學年|個月|天|冊'),
    (r'如何|怎麼|流程|步驟|辦理', r'填寫|申請|提交|繳交|繳回|辦理|提出|登入|系統'),
)
_FILLER = re.compile(r'請問|大同大學|學校|如何|怎麼|什麼|哪些|是否|可以|需要|我要|我想|多少|幾天|的|嗎|呢|？|\?')
_HISTORY = re.compile(r'(?:民國\s*\d+\s*年\s*\d+\s*月\s*\d+\s*日\s*(?:經)?\s*\S{0,12}?(?:會議|校務會議)\S{0,6}?通過\s*)+')
_BOILERPLATE = re.compile(r'特訂定|特設立|訂定本|以下簡稱|網站地圖|瀏覽人次|回到頂端|最後更新|版權所有|^(?:本|此).{0,12}(?:辦法|要點|規定)經.*會議.*(?:通過|修訂)')


def _hours_summary(question: str, text: str) -> str | None:
    """只整理明確標示平日、週六兩欄的開館表；其他版型交回一般摘要。"""
    if not re.search(r'開放時間|開館時間|幾點|閉館', question):
        return None
    header = re.search(r'週一\s*[～~至－-]\s*週五.{0,30}?週六', text)
    if not header:
        return None
    clock = r'\d{1,2}:\d{2}\s*[~～－–-]\s*\d{1,2}:\d{2}'
    rows = re.findall(r'([\u3400-\u9fff]{2,8})\s*(?:[（(][^）)]{1,12}[）)])?\s*(?:\dF\s*)?('
                      + clock + r')\s+(' + clock + r')', text[header.end():])
    if not rows:
        return None
    specific = [row for row in rows if row[0] in question]
    rows = specific or rows[:3]
    parts = [f'{name}：週一至週五 {weekday}、週六 {saturday}' for name, weekday, saturday in rows]
    if re.search(r'寒暑假|連續假日', text):
        parts.append('寒暑假及連假時段請查官方公告')
    return '；'.join(parts) + '。'


def concise_summary(question: str, text: str, title: str = '', limit: int = 220,
                    max_sentences: int = 3) -> str | None:
    """選出最多三個完整且相關的句子，不刪除句內否定、例外、日期或資格限制。"""
    body = _HISTORY.sub(' ', text or '')
    body = re.sub(r'【附件\s*PDF[^】]*】', ' ', body)
    body = re.sub(r'[ \t\r\f\v]+', ' ', body).strip()
    if not body:
        return None
    hours = _hours_summary(question, body)
    if hours:
        return hours
    # 分條法規常在同一行；僅以明確條次和句尾斷句，不拆分逗號、分號內的限制條件。
    body = re.sub(r'\s+(?=(?:第[一二三四五六七八九十百\d]+條|[一二三四五六七八九十]+、))', '\n', body)
    sentences = []
    for part in re.split(r'(?<=[。！？!?])\s*|\n+', body):
        part = re.sub(r'^(?:第[一二三四五六七八九十百\d]+條|[一二三四五六七八九十]+、)\s*', '', part).strip()
        if title and part.startswith(title):
            part = part[len(title):].lstrip(' ：:。')
        if len(part) < 8 or _BOILERPLATE.search(part) or part in sentences:
            continue
        # 例外若另成一句，與前句一併保留，不能只摘出有利條件。
        if sentences and re.match(r'但|惟|除非|若|不過|寒暑假|連續假日', part):
            sentences[-1] = sentences[-1].rstrip('。') + '。' + part
        else:
            sentences.append(part)
    if not sentences:
        return None
    q = _FILLER.sub(' ', question)
    terms = {word[i:i+2] for word in re.findall(r'[\u3400-\u9fff]+', q) for i in range(len(word)-1)}
    title_terms = {title[i:i+2] for i in range(len(title)-1)}
    # 「門檻怎麼查」問的是門檻，不能讓「怎麼」把登錄／申請流程排到前面。
    rules = _FOCUS[:-1] if any(re.search(ask, question) for ask, _ in _FOCUS[:-1]) else _FOCUS[-1:]
    patterns = [re.compile(target) for ask, target in rules if re.search(ask, question)]

    def score(pair):
        index, sentence = pair
        value = sum(1 if t in title_terms else 3 for t in terms if t in sentence)
        value += sum(8 for pattern in patterns if pattern.search(sentence))
        return value, -index

    chosen, used = [], 0
    ranked = sorted(enumerate(sentences), key=score, reverse=True)
    best_score = score(ranked[0])[0]
    for index, sentence in ranked:
        if len(chosen) >= max_sentences:
            break
        if len(sentence) > limit or used + len(sentence) > limit:
            continue
        if chosen and score((index, sentence))[0] < max(1, best_score * 0.8):
            continue
        chosen.append((index, sentence))
        used += len(sentence)
    if not chosen:
        return None
    return ''.join(s.rstrip('。') + '。' for _, s in sorted(chosen))


def present_reply(question: str, response: dict) -> dict:
    """聊天先呈現直接結論；完整答案保留供展開與既有 API 使用。"""
    result = dict(response)
    original = str(result.get('answer') or result.get('summary') or '')
    lead = result.pop('brief_summary', None)
    points = list(result.pop('brief_points', []))
    notice = result.pop('brief_notice', '')
    if not lead and result.get('evidence_status') == 'body_list':
        lead = '目前收錄的相關項目有：'
        points = [s['title'] for s in result.get('sources', [])[:3]]
        notice = '以上為已收錄項目，並非全校完整清單。'
    if not lead and result.get('status') == 'no_evidence':
        unit = (result.get('sources') or [{}])[0].get('unit')
        lead = (f'目前還無足夠資料確認，建議先洽「{unit}」。' if unit else
                '目前還無足夠資料確認。請補充具體事項或適用學年度，我再幫你查。')
    if not lead and re.search(r'開館時間|開放時間|幾點', question):
        # 正文已整理的開館表改列短重點，不把三個區域擠在同一段。
        rows = re.findall(r'([\u3400-\u9fff]{2,8})：週一至週五 ([^；。]+)', original)
        if rows:
            points = [f'{name}：平日 {times}' for name, times in rows[:3]]
            specific = [p for p in points if p.split('：')[0] in question]
            if specific:
                lead, points = specific[0] + '。', []
            else:
                lead = '圖書館各區開放時間不同：'
            if '寒暑假' in original:
                notice = '寒暑假與連假時段請查官方公告。'
    if not lead:
        # 來源名稱已在來源面板，不再佔用主回答第一行。
        text = re.sub(r'^依[《「].*?[》」](?:官方網頁)?[：:]?', '', original).strip()
        lead = (concise_summary(question, text, limit=110, max_sentences=1)
                or concise_summary(question, text, limit=170, max_sentences=1)
                or (text if len(text) <= 170 else None))
    if not lead:
        lead = '這份資料包含多項條件。你想先確認資格、準備文件，還是辦理期限？'
    result['summary'] = lead
    result['key_points'] = points
    result['notice'] = notice
    result['details'] = result.get('details') or (original if original != lead else '')
    result['presentation_version'] = 2
    return result
