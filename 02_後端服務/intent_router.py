"""Uni-Bean v1.0：主題意圖判斷及安全的跨輪脈絡延續。
規則式分類器為主題安全閘門，不將分類結果當作答案內容或官方核實。
"""
from __future__ import annotations
from dataclasses import dataclass
import re

TOPIC_LABELS = {
    "transfer": "轉系與轉組", "course": "選課與課程", "registration": "學籍與註冊",
    "graduation": "畢業與學分", "scholarship": "獎助學金", "tuition": "學費與繳費",
    "documents": "證明文件", "student_life": "校園生活服務",
    "administration": "行政申辦", "campus": "校園導航", "about": "認識大同",
    "small_talk": "一般對話", "unknown": "其他校務問題",
}
_PATTERNS = {
    "course": [r"選課",r"加退選",r"退選課",r"課程加簽",r"加簽",r"超修",r"修課",r"課表",r"課程.*(?:查詢|時間|大綱)",r"課程規劃",r"先修"],
    "transfer": [r"轉系",r"轉組",r"換系",r"跨系轉",r"轉(?:入|到|至|往|去|進)\s*(?:資工|資經|事資|資訊工程學系|事業與資訊經營學系)",r"轉入.{0,12}學系",r"(?:資工系?|資經系?|事資系?|資訊工程學系|事業與資訊經營學系)\s*(?:想|要|申請)?\s*轉(?:入|到|至|往|去|進)?\s*(?:資工系?|資經系?|事資系?|資訊工程學系|事業與資訊經營學系)",r"從.{2,20}系.{0,12}轉(?:入|到|至|去|往|進)?.{0,15}系"],
    "registration": [r"學籍",r"註冊",r"休學",r"復學",r"保留入學",r"入學報到",r"新生報到",r"轉學生入學"],
    "graduation": [r"畢業",r"畢業門檻",r"學分抵免",r"修業規定",r"學分還差",r"剩餘學分",r"修滿學分"],
    "scholarship": [r"獎學金",r"助學金",r"獎助",r"助學貸款",r"生活助學",r"補助申請"],
    "tuition": [r"學雜費",r"學費",r"繳費",r"繳款",r"註冊費"],
    "documents": [r"成績單",r"在學證明",r"修業證明",r"畢業證書",r"證明文件",r"補發證書",r"證書補發"],
    "student_life": [r"宿舍",r"住宿",r"圖書館",r"借書",r"校園網路",r"Wi.?Fi",r"學生社團",r"諮商",r"心理輔導"],
    "administration": [r"行政處室",r"承辦單位",r"找哪個單位",r"行政申辦",r"總務處",r"教務處",r"資訊服務",r"維修申請"],
    "campus": [r"校園地圖",r"導航",r"怎麼到大同",r"去大同大學",r"交通路線",r"台北車站.*大同大學",r"交通資訊",r"(?:搭|坐)(?:公車|捷運)",r"(?:公車|捷運).{0,6}(?:到|去|往)",r"(?:大同|學校|校園).{0,6}(?:停車)",r"(?:如何|怎麼|怎樣)(?:去|到|前往)(?:大同|學校|你們學校)"],
    "about": [r"學校特色",r"(?:大同|學校|貴校).{0,8}(?:特色|簡介|介紹|歷史|沿革)",r"創校",r"校史",r"創辦人",r"校徽",r"認識大同",r"(?:大同|學校).{0,6}有哪些學院"],
}
_SHORT_FOLLOWUP = re.compile(r"^(?:那|然後|另外|如果|所以|請問|請再|那麼|還有|順便|那我|這樣|可以再)?(?:需要|要|如何|怎麼|何時|什麼|哪些|多久|多少|在哪|在哪裡|能不能|可以|是否|還要|有沒有|怎樣|截止|何時|要帶|準備|繳交|下載|申請|費用|文件|時間|步驟|條件|日期|資料|流程|表單|幾月|期限|也需要|也可以).{0,24}[?？]?$", re.I)


def explicit_topic(text: str) -> str | None:
    q = str(text or '').strip()
    if not q:
        return None
    counts = {topic: sum(bool(re.search(p, q, re.I)) for p in pats)
              for topic, pats in _PATTERNS.items()}
    if not any(counts.values()):
        return None
    # 「轉系後要選課」、「轉系成功後加退選」問的是選課，不沿用轉系規定。
    if counts['course'] and (not counts['transfer'] or re.search(r'轉系.{0,8}(?:後|之後|成功).*?(?:選課|加退選|修課|課表)', q) or re.search(r'(?:不要|不是|無關).{0,5}轉系.{0,15}(?:選課|加退選)',q)):
        return 'course'
    # 「從資工轉入事資」是轉系方向；不能只因提及資工就引用資工的轉入條件。
    if counts['transfer']:
        return 'transfer'
    for topic in ('documents', 'scholarship', 'graduation', 'registration', 'tuition',
                  'student_life', 'administration', 'campus', 'about'):
        if counts[topic]:
            return topic
    return 'course' if counts['course'] else None


def resolve_intent(question: str, context: list | None = None) -> dict:
    topic = explicit_topic(question)
    inherited = False
    previous_question = ''
    period_followup = re.fullmatch(r'(?:那|我要查|我想查)?\s*(?:(?:11\d)\s*學年度)?\s*(?:上學期|下學期|本學期|這學期|第[一二12]學期)[？?。\s]*', str(question).strip())
    if not topic and (_SHORT_FOLLOWUP.search(str(question).strip()) or period_followup) and context:
        for turn in reversed(context[-6:]):
            if not isinstance(turn, dict):
                continue
            previous_question = str(turn.get('question') or '')[:500]
            prior_topic = str(turn.get('topic') or explicit_topic(previous_question) or '')
            if prior_topic in TOPIC_LABELS and prior_topic not in ('unknown', 'small_talk'):
                topic = prior_topic
                inherited = True
                break
    topic = topic or 'unknown'
    return {'topic': topic, 'topic_label': TOPIC_LABELS[topic],
            'inherited': inherited, 'previous_question': previous_question if inherited else ''}


def topic_of_document(title: str, source_code: str = '', text: str = '') -> str:
    """文件主題：先看標題；標題無法判斷時，再看正文開頭（避免多數公告被歸為未知而無法檢索）。"""
    if source_code == 'REG-TRANSFER':
        return 'transfer'
    return explicit_topic(title) or (explicit_topic(str(text or '')[:400]) if text else None) or 'unknown'


_GREETING = re.compile(r"^(?:你好|您好|哈囉|哈啰|嗨|安安|hi|hello|hey|早安|午安|晚安|豆豆你好|嗨豆豆)[\s!！。.~～呀啊喔哦]*$", re.I)
_THANKS = re.compile(r"^(?:謝謝|感謝|多謝|thanks?|thank you|3q|辛苦了)[\s!！。.~～你您啦喔哦]*$", re.I)
_IDENTITY = re.compile(r"(?:你是誰|你叫什麼|介紹(?:一下)?你自己|你(?:會|能|可以)做什麼|你有什麼功能|怎麼使用(?:你|這個系統|Uni-?Bean))", re.I)
_OFFTOPIC = re.compile(r"(?:天氣|講(?:個|一個)?笑話|午餐吃什麼|晚餐吃什麼|股票|樂透|星座)")


def small_talk(text: str) -> str | None:
    """一般寒暄或明顯非校務問題；只回應引導，不套用任何校務知識。"""
    q = str(text or '').strip()
    if not q or len(q) > 40:
        return None
    if _GREETING.match(q):
        return 'greeting'
    if _THANKS.match(q):
        return 'thanks'
    if _IDENTITY.search(q):
        return 'identity'
    if _OFFTOPIC.search(q) and not explicit_topic(q):
        return 'offtopic'
    return None
