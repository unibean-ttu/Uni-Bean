"""Uni-Bean v1.0：依問題類型讀取已查閱來源 JSON，提供可追溯的低風險指引。"""
from __future__ import annotations
from pathlib import Path
import json
from .intent_router import TOPIC_LABELS
from .answer_summary import concise_summary
import re

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT/'04_爬蟲與同步'/'06_多主題官方知識卡.json'


_cache: dict = {'mtime': None, 'items': []}


def records():
    """讀取知識卡；檔案未變更時使用快取，避免每題重讀 JSON。"""
    mtime = FILE.stat().st_mtime
    if _cache['mtime'] != mtime:
        _cache['items'] = json.loads(FILE.read_text(encoding='utf-8-sig'))['items']
        _cache['mtime'] = mtime
    return _cache['items']


_GENERAL = ('general','process','applications','regulations','enrollment','proof','billing','route')


def _score(q: str, item: dict, role: str = 'student') -> int:
    score = 0
    for key in item.get('keywords',[]):
        if key and key in q:
            score += 10 + min(len(key),8)
    roles = item.get('roles') or []
    if roles:
        # 有身分限定的卡片：身分相符加分，不符則大幅降分（避免校友拿到在校生流程）。
        score += 6 if role in roles else -40
    # 一般入口卡只在同分時作為備援，不能壓過關鍵字更明確的專門卡片。
    if item.get('subtopic') in _GENERAL and score <= 0:
        score += 1
    return score


def topic_answer(question: str, topic: str, role: str='student') -> dict | None:
    candidates = [v for v in records() if v['topic'] == topic]
    if not candidates:
        return None
    # 同分時，偏好非一般入口（較具體）的卡片。
    candidates = sorted(candidates, key=lambda x: (_score(question,x,role), x.get('subtopic') not in _GENERAL), reverse=True)
    chosen = candidates[0]
    # An explicitly requested different year must not inherit a 115-specific notice.
    ym = re.search(r'(?<!\d)(11[0-9])\s*學年度',question)
    wanted_year = int(ym.group(1)) if ym else None
    item_year = re.search(r'(?<!\d)(11[0-9])\s*學年度',chosen['title'])
    if wanted_year and item_year and int(item_year.group(1)) != wanted_year:
        safe = next((v for v in candidates if not re.search(r'(?<!\d)11[0-9]\s*學年度',v['title'])),None)
        if safe:
            chosen = safe
        else:
            msg = f'你查詢的是 {wanted_year} 學年度；目前這份摘要為 {item_year.group(1)} 學年度，不能直接套用。請查看對應學年度官方公告。'
            return {'answer':msg,'summary':msg,'steps':[], 'next':[], 'sources':[],
                    'tip':'未找到對應學年度的已核實文件。','topic':topic,
                    'topic_label':TOPIC_LABELS.get(topic,topic),
                    'status':'needs_clarification','evidence_status':'year_mismatch',
                    'verified_by_school':False,'role':role}
    source = {'title':chosen['title'],'url':chosen['url'],'unit':chosen['unit'],
              'date': None, 'excerpt':chosen['summary'][:240]}
    evidence = chosen.get('verification','official_directory')
    reviewed = chosen.get('reviewed_at') or '先前'
    tip = f'依 {reviewed} 公開資料整理；期限與資格請以最新官方公告為準。'
    if evidence == 'official_directory':
        tip = '目前核實的是官方網站入口，沒有足夠的全文可確認具體時程、費用或個人資格；請開啟官方頁面核對。'
    if topic == 'graduation':
        tip += ' 系統不會自行計算個人剩餘學分。'
    summary = (concise_summary(question, chosen['summary']) if len(chosen['summary']) > 140 else chosen['summary'])
    summary = summary or '已找到相關辦理資訊，請查看官方來源，或補充你想確認的項目。'
    brief = next((item for item in chosen.get('brief_answers', [])
                  if (not item.get('when') or re.search(item['when'], question))
                  and (not item.get('roles') or role in item['roles'])), {})
    return {'answer':summary,'summary':summary,
            'brief_summary':brief.get('summary'), 'brief_points':brief.get('points', []),
            'brief_notice':brief.get('notice', ''),
            'steps':chosen.get('steps',[])[:5], 'next':chosen.get('next',[])[:3],
            'sources':[source], 'tip':tip, 'status':'official_guidance',
            'evidence_status':evidence,'verified_by_school':False, 'topic':topic,
            'topic_label':TOPIC_LABELS.get(topic,topic), 'knowledge_id':chosen['id'],
            'reviewed_at':chosen.get('reviewed_at'),'role':role}
