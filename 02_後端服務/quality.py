"""Uni-Bean evidence-first answer guardrails.

This is deliberately rule-based and transparent: it does not claim to measure
accuracy. Verified-answer metrics require a separately curated gold dataset.
"""
from __future__ import annotations
import re
from datetime import date
from typing import Any

ROLE_NAMES = {
    'student': '在校學生', 'new': '新生', 'alumni': '畢業校友',
    'teacher': '教職員', 'parent': '家長', 'visitor': '訪客',
}
ROLE_CLUES = {
    'alumni': ('校友', '畢業生', '離校生'),
    'new': ('新生', '入學新生'),
    'student': ('在校生', '在校學生'),
    'teacher': ('教職員', '教師專用', '教職員工'),
}
SENSITIVE_TERMS = ('我還差', '剩餘學分', '我的成績', '我的學分', '個人課表', '個人成績', '學號查詢', '登入密碼')
IMPORTANT = ('申請', '資格', '門檻', '費用', '多少錢', '期限', '截止', '繳費', '抵免', '學分', '時間', '畢業', '退學', '註冊', '選課',
             # 規章、學年度適用性一律不交給語言模型推論（Ollama 實測曾自行推論跨學年度適用）。
             '規定', '辦法', '規章', '學則', '修業', '適用', '學年度')
ROLE_NEED = ('成績單', '在學證明', '畢業門檻', '學分抵免', '休學', '復學', '畢業資格')
YEAR_RE = re.compile(r'(?:民國)?(?<!\d)(11[0-9]|20\d{2})(?:\s*學年度|\s*年|[-/]\s*[12]\s*學期)')
IGNORE = ('大同大學', '請問', '我想', '如何', '怎麼', '可以', '是否', '請', '問', '一下', '的', '了')


def role_of(role: str) -> str:
    return role if role in ROLE_NAMES else 'visitor'


def request_year(question: str) -> int | None:
    m = YEAR_RE.search(question)
    if not m:
        return None
    n = int(m.group(1))
    return n + 1911 if n < 1911 else n


def document_year(doc: dict[str, Any]) -> int | None:
    text = str(doc.get('title') or '')[:140]
    return request_year(text)


def required_role(doc: dict[str, Any]) -> str | None:
    title = str(doc.get('title') or '')[:150]
    hits = [r for r, terms in ROLE_CLUES.items() if any(t in title for t in terms)]
    return hits[0] if len(hits) == 1 else None


def eligible(doc: dict[str, Any], role: str, year: int | None) -> bool:
    dr = required_role(doc)
    if dr and dr != role:
        return False
    dy = document_year(doc)
    # An explicit different academic year in the title must never be presented
    # as matching the question's requested year.
    if year and dy and year != dy:
        return False
    return True


_PRIVATE_RE = re.compile(
    r'我(?:還|目前|現在)?(?:剩|差|缺|少)(?:了)?(?:幾|多少)?(?:個)?學分'
    r'|我(?:的)?(?:學分|成績|GPA|排名|名次|課表|選課結果|修課紀錄|歷年成績|學號|密碼)'
    r'|(?:老師|教授|同學|助教).{0,6}的(?:個人)?(?:課表|成績|學號|電話|住址)'
    r'|(?:幫我|替我)(?:查|算|看)(?:一下)?(?:我的)?(?:學分|成績|課表)', re.I)


def private_question(question: str) -> bool:
    # 「我的成績單怎麼申請」、「我的學分抵免」是公開申辦流程，不是查個人資料。
    q = re.sub(r'成績單|學分抵免|學分費|課表查詢系統', '', str(question))
    return any(t in q for t in SENSITIVE_TERMS) or bool(_PRIVATE_RE.search(q))


def private_about_teacher(question: str) -> bool:
    return bool(re.search(r'(?:老師|教授|助教).{0,6}(?:的)?(?:個人)?課表', question))


def role_ambiguity(question: str, role: str) -> bool:
    """Explicit contradiction, e.g. selected student but question says alumnus."""
    q_roles = [r for r, terms in ROLE_CLUES.items() if any(x in question for x in terms)]
    return bool(q_roles and role not in q_roles)


def extract_key_terms(question: str) -> list[str]:
    s = question
    for token in IGNORE:
        s = s.replace(token, '')
    # User-facing explanation; not a replacement for FTS query parsing.
    words = re.findall(r'[\u3400-\u9fff]{2,}|[A-Za-z]{3,}|\d{3,4}', s)
    return words[:8]


def assess_evidence(question: str, docs: list[dict[str, Any]], role: str = 'student') -> dict[str, Any]:
    role = role_of(role)
    year = request_year(question)
    relevant = [d for d in docs if eligible(d, role, year)]
    supported = [d for d in relevant if len((d.get('text') or '').strip()) >= 90]
    # Dates in the publication are not the legal validity of a regulation.
    # Do not infer validity merely from a recent post date.
    detail_sufficient = bool(supported)
    return {
        'role': role, 'role_label': ROLE_NAMES[role], 'requested_year': year,
        'documents_considered': len(docs), 'documents_eligible': len(relevant),
        'documents_with_body': len(supported), 'detail_sufficient': detail_sufficient,
        'eligible': relevant, 'supported': supported,
        'sensitive': private_question(question),
        'role_conflict': role_ambiguity(question, role),
        'needs_exact_rules': any(t in question for t in IMPORTANT),
        'needs_role': any(t in question for t in ROLE_NEED),
    }


def safe_fallback(question: str, docs: list[dict[str, Any]], role: str) -> dict[str, Any]:
    analysis = assess_evidence(question, docs, role)
    base = {
        'steps': [], 'next': [], 'sources': [],
        'role': analysis['role'], 'requested_year': analysis['requested_year'],
        'evidence_status': 'insufficient', 'verified_by_school': False,
    }
    if analysis['sensitive']:
        if private_about_teacher(question):
            message = ('教師或其他人的「個人課表」屬於個人資料，Uni-Bean 不會查詢或推測。'
                       '若想知道某位老師開設哪些課程，請使用學校公開的課程查詢系統，或洽詢該系系辦。')
            steps = ['開啟課務組公開課程查詢入口，以課程或教師名稱查詢公開開課資訊。',
                     '需要聯繫老師時，請透過系辦或校方公開的聯絡方式。']
        else:
            message = ('這涉及個人校務資料（成績、已修或剩餘學分、個人課表等），Uni-Bean 沒有串接校方授權系統，'
                       '不會查詢或自行推算。請登入學校校園資訊系統，或洽註冊課務組、系辦確認。')
            steps = ['登入學校校園資訊系統查詢個人成績與修課紀錄。',
                     '對畢業學分有疑問時，攜帶歷年成績向系辦或註冊課務組確認。']
        return {**base, 'answer': message, 'summary': message, 'status': 'restricted', 'steps': steps,
                'tip': '沒有取得校方帳號授權，不會嘗試存取個人資料。公開規定（例如畢業門檻）仍可詢問。'}
    if analysis['role_conflict']:
        message = f'目前選擇的身分是「{analysis["role_label"]}」，但問題中提到了不同身分。請先切換右上角身分再提問，避免套用錯誤規定。'
        return {**base, 'answer': message, 'summary': message, 'status': 'needs_clarification',
                'tip': '在校生、校友、教職員等可能適用不同申請辦法。'}
    if docs and not analysis['eligible']:
        message = '找到相關公開文件，但文件標示的身分或學年度與你的查詢不符，不能用來回答。建議更改查詢條件或向承辦單位確認。'
        return {**base, 'answer': message, 'summary': message, 'status': 'mismatch',
                'tip': '已阻止套用不相符的資料版本。'}
    message = '目前沒有找到足夠且適用的官方公開資料來確認這個問題，請補充具體業務、身分或學年度，或向相關校方單位查詢。'
    return {**base, 'answer': message, 'summary': message, 'status': 'no_evidence',
            'tip': '沒有可靠證據時不猜測答案；請不要把查詢結果誤當成校方核定。'}


def public_sources(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{'title': str(d.get('title') or ''), 'url': str(d.get('url') or ''),
             'unit': str(d.get('source') or ''), 'date': d.get('date'),
             'excerpt': str(d.get('summary') or d.get('text') or '')[:240]} for d in docs]
