"""Uni-Bean 轉系 Demo：已查閱官方來源摘要 + 可執行的校網 / PDF 同步。
不偽造下載狀態；本機快照不是即時爬蟲紀錄，無法代替校方核定。
"""
from __future__ import annotations
import hashlib
import io
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / '04_爬蟲與同步' / '轉系專題_已查閱官方來源.json'
CRITERIA = ROOT / '04_爬蟲與同步' / '轉系規定_115學年度_結構化.json'
SYNC_LOG = ROOT / '04_爬蟲與同步' / '轉系同步紀錄.json'
PDF_DIR = ROOT / '04_爬蟲與同步' / '轉系附件_實際擷取'
ENTRY = 'https://reg.ttu.edu.tw/p/412-1032-920.php'
MAX_PDF_BYTES = 7_000_000
AGENT = 'UniBeanEducationalProject/1.0 (+public-information-research; polite crawler)'


def source_records():
    return json.loads(MANIFEST.read_text(encoding='utf-8'))['items']


def transfer_query(question: str) -> bool:
    # 轉學生（入學類別）不等於在校學生轉系。
    q = str(question).replace('轉學生', '')
    return bool(re.search(r'轉系|轉組|換系|跨系轉|轉(?:入|到|至|去|往|進)?[^，。\s]{0,12}(?:系|事資|資工|資經)', q))


def seeded_items():
    items=[]
    for doc in source_records():
        items.append(dict(id=hashlib.sha256(doc['url'].encode()).hexdigest()[:18],
         title=doc['title'],url=doc['url'],source=doc['source'],source_code='REG-TRANSFER',
         label='轉系專題・已查閱官方來源（非即時同步）',date=None,
         summary=doc['summary'],text=doc['summary']))
    return items


def load_snapshot(store):
    """Readable local evidence snapshot; does not imply a live network crawl."""
    rows=seeded_items()
    with store.lock,store.connect() as con:
        existing={r['id'] for r in con.execute("SELECT id FROM notices WHERE source_code='REG-TRANSFER'")}
    pending=[r for r in rows if r['id'] not in existing]
    if pending: store.save_batch(pending)


def _url_allowed(url: str) -> bool:
    try:
        parsed=urlparse(url)
        return (parsed.scheme=='https' and parsed.hostname=='reg.ttu.edu.tw' and
                not parsed.username and not parsed.password and parsed.port in (None,443))
    except ValueError:
        return False


def _fetch(url: str, expect: str, limit: int) -> bytes:
    if not _url_allowed(url):
        raise ValueError('Only reg.ttu.edu.tw HTTPS source is permitted')
    with httpx.Client(timeout=httpx.Timeout(18,connect=6),follow_redirects=False,
                      headers={'User-Agent':AGENT},trust_env=True) as client:
        for _ in range(3):
            with client.stream('GET',url) as resp:
                if resp.status_code in (301,302,303,307,308):
                    next_url=httpx.URL(url).join(resp.headers.get('location',''))
                    if not _url_allowed(str(next_url)):
                        raise ValueError('Blocked off-domain redirect')
                    url=str(next_url)
                    continue
                resp.raise_for_status()
                content=bytearray()
                for chunk in resp.iter_bytes():
                    content.extend(chunk)
                    if len(content)>limit:
                        raise ValueError('Document exceeds safety size limit')
                raw=bytes(content)
                if expect=='pdf' and not raw.startswith(b'%PDF-'):
                    raise ValueError('Response is not a PDF')
                if expect=='html' and not (b'<' in raw[:1000]):
                    raise ValueError('Response is not HTML')
                return raw
    raise ValueError('Too many redirects')


def fetch_pdf_text(url: str):
    """Fetch official PDF and extract text for FTS; 12-page, 7 MB cap."""
    from pypdf import PdfReader
    raw=_fetch(url,'pdf',MAX_PDF_BYTES)
    doc=PdfReader(io.BytesIO(raw),strict=False)
    text='\n'.join((p.extract_text() or '') for p in doc.pages[:12]).strip()
    if len(text)<40:
        raise ValueError('PDF has no extractable text; manual review required')
    return text[:25000],raw


def fetch_html_text(url: str):
    raw=_fetch(url,'html',1_500_000)
    soup=BeautifulSoup(raw,'html.parser')
    for bad in soup(['script','style','noscript','nav','footer','header']):bad.decompose()
    main=soup.select_one('.mcont, .mcontent, .content, main, body')
    return (main or soup).get_text(' ',strip=True)[:14000]


def sync_transfer(store, save_pdf=True):
    """Live fetch: separate status from prechecked summaries. Keep old data on failure."""
    started=datetime.now(timezone.utc).isoformat()
    results=[]
    for doc in source_records():
        state=dict(id=doc['id'],title=doc['title'],url=doc['url'],status='error',chars=0)
        try:
            if doc['type']=='pdf':
                text, raw=fetch_pdf_text(doc['url'])
                if save_pdf:
                    PDF_DIR.mkdir(exist_ok=True,parents=True)
                    # Only fixed filenames, never untrusted server-supplied paths.
                    (PDF_DIR/(doc['id']+'.pdf')).write_bytes(raw)
                    state['sha256']=hashlib.sha256(raw).hexdigest()
            else:
                text=fetch_html_text(doc['url'])
            if len(text)<60:raise ValueError('Not enough extractable content')
            from .main import clean
            item=dict(id=hashlib.sha256(doc['url'].encode()).hexdigest()[:18],
                title=doc['title'],url=doc['url'],source=doc['source'],
                source_code='REG-TRANSFER',label='轉系專題・已即時擷取',date=None,
                summary=clean(text,240),text=text)
            store.save_batch([item])
            state.update(status='ok',chars=len(text))
        except Exception as exc:
            state['reason']=f'{type(exc).__name__}: {str(exc)[:180]}'
        results.append(state)
        time.sleep(0.35)
    report={'checked_at':started,'ok':sum(x['status']=='ok' for x in results),
           'failed':sum(x['status']!='ok' for x in results),'results':results,
           'notice':'ok=此電腦本次實際完成下載與解析；其他資料仍只能視為過往查閱的官方來源摘要。'}
    SYNC_LOG.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report


def last_sync():
    if not SYNC_LOG.exists():return None
    try:return json.loads(SYNC_LOG.read_text(encoding='utf-8'))
    except (ValueError,OSError):return None


def _source(doc):
    return {'title':doc['title'],'url':doc['url'],'unit':doc['source'],
            'date':None,'excerpt':doc['summary'][:230]}


def criteria_registry():
    """唯一且有明確學年度的轉系系別規定，不以關鍵字出現即推論目標系別。"""
    return json.loads(CRITERIA.read_text(encoding='utf-8'))


def parse_transfer_direction(question: str):
    """從/由 A 轉入 B : A=原系所，B=擬轉入系所。相同別名以最長者優先。"""
    q = re.sub(r"\s+", "", str(question))
    departments=criteria_registry()['departments']
    choices=[]
    for d in departments:
        for a in d['aliases']:
            choices.append((a,d['id'],d['name']))
    choices.sort(key=lambda v:len(v[0]),reverse=True)
    found=[]
    i=0
    while i<len(q):
        chosen=next((c for c in choices if q.startswith(c[0],i)),None)
        if chosen:
            found.append({'id':chosen[1],'name':chosen[2],'alias':chosen[0],'start':i,'end':i+len(chosen[0])})
            i+=len(chosen[0])
        else:
            i+=1
    # 去除重複提及同學系，保留位置以判別句法方向。
    origin=None; destination=None
    origin_markers=('從','由','原系','原本在','現在在','目前在','就讀','我是','原就讀','原學系')
    dest_markers=('轉入','轉到','轉至','轉去','轉往','轉進','申請轉入','想轉','要轉','轉成','轉為')
    for f in found:
        before=q[max(0,f['start']-18):f['start']]
        # 優先查與此學系相鄰的片語，不能因為句中有「資工」就認定是轉入資工。
        if re.search(r'(?:從|由|原本在|目前在|現在在|原系(?:是)?|目前就讀|就讀於|我是)\s*$',before):
            origin=f
        if re.search(r'(?:轉入|轉到|轉至|轉去|轉往|轉進|想轉|要轉|轉成|轉為|申請到)\s*$',before):
            destination=f
    # 「資工系轉入事資系」: 明示方向時第一個是原系，第二個才是目的系。
    if destination and origin is None:
        earlier=[f for f in found if f['end'] <= destination['start'] and f['id'] != destination['id']]
        if earlier:
            between=q[earlier[-1]['end']:destination['start']]
            if re.search(r'轉(?:入|到|至|去|往|進)?',between): origin=earlier[-1]
    if not origin and not destination and len(found)==2 and found[0]['id'] != found[1]['id']:
        between=q[found[0]['end']:found[1]['start']]
        if re.fullmatch(r'(?:想|要|希望)?轉(?:入|到|至|去|往|進)?',between):
            origin, destination=found[0], found[1]
    if origin and destination is None:
        later=[f for f in found if f['start']>=origin['end'] and f['id'] != origin['id']]
        if later:
            between=q[origin['end']:later[0]['start']]
            if re.search(r'轉(?:入|到|至|去|往|進)?',between):destination=later[0]
    if not destination and not origin and len(found)==1:
        f=found[0]
        before=q[max(0,f['start']-14):f['start']]
        if re.search(r'(?:轉入|轉到|轉至|轉去|轉往|想轉|要轉|轉進)\s*$',before):destination=f
    ids=[f['id'] for f in found]
    # 多學系但沒有足夠方向線索 -> 不猜測目的系。
    ambiguous=(len(set(ids))>1 and destination is None)
    return {'from':origin['id'] if origin else None,'to':destination['id'] if destination else None,
            'from_name':origin['name'] if origin else None,
            'to_name':destination['name'] if destination else None,
            'mentioned':[f['id'] for f in found], 'ambiguous':ambiguous}


def _academic_year(question: str):
    years=re.findall(r'(?<!\d)(11[0-9])\s*學年度',question)
    return int(years[0]) if years else None


def _needs_deadline(question: str):
    return any(t in question for t in ('何時','截止','期限','幾月','日期','現在可以','現在還可以','目前還能','這學期','115年','116年'))


def answer_transfer(q: str, role='student'):
    docs={d['id']:d for d in source_records()}
    general=docs['transfer_policy']; criteria=docs['transfer_115']; form=docs['transfer_form']
    rules=criteria_registry()
    year=_academic_year(q)
    direction=parse_transfer_direction(q)
    destinations={d['id']:d for d in rules['departments']}
    dest=destinations.get(direction['to'])
    sources=[_source(general)]
    next_questions=['我從資工系轉入事資系，115學年度有什麼規定？','轉系申請書在哪裡下載？']
    tip=('這是2026-11-24查閱的官方公開文件摘要，不是本次即時網路抓取，亦非校方核准；'
         '申請期限、名額、抵免及個人資格請以最新公告和官方原始文件為準。')
    summary=('依《大同大學學生轉系辦法》，在學學生原則上修業滿一學年以上才能申請轉系，'
             '休學期間不得申請。須在公告期限內備妥申請書、歷年成績單與其他資料。')
    steps=['依最新公告確認受理期限及擬轉入學系規定。',
           '備妥轉系申請書、歷年成績單及轉入系所要求的資料。',
           '依校方程序送交教務處註冊課務組審查。']
    status='official_retrieval'
    if year is not None and year != rules['academic_year'] and (dest or direction['mentioned']):
        summary=f'你詢問 {year} 學年度的轉系條件；目前結構化資料只有 115 學年度。不能拿115學年度的轉入條件直接套用 {year} 學年度。請核對該年度官方規定。'
        steps=['開啟對應學年度的校方原始規定。','依擬轉入學系確認甄選條件及最新公告。']
        status='needs_clarification'
    elif _needs_deadline(q):
        summary='目前這份已查閱資料沒有足以確認「現在」轉系申請截止日的最新公告。轉系辦法要求在學校公告期限內申請；不能把以前學年度的日期當作本年度期限。'
        steps=['前往註冊課務組轉系專區與當學年度行事曆確認受理時程。','若資訊不明，向教務處註冊課務組確認。']
    elif any(t in q for t in ('申請書','表單','下載','準備什麼','繳交','文件')):
        relation = (f'從{direction["from_name"]}轉入{dest["name"]}'
                    if dest and direction['from_name'] else (f'轉入{dest["name"]}' if dest else '申請轉系'))
        summary=(f'你詢問的是「{relation}」，準備文件時應以「擬轉入的學系」要求為準。'
                 '依目前查閱的官方表單，通常須備妥轉系申請書、歷年成績單及擬轉入學系要求的附件。'
                 '本次參考的官方表單附註寫有「未滿20歲須附家長同意書」，但此舊表單是否仍適用必須核對最新版。')
        if dest: sources.insert(0,_source(criteria))
        sources.append(_source(form))
        steps=['從官方來源下載轉系申請書。','填寫原學系、擬轉入學系及年級，備妥成績單與附件。','依最新公告期限向註冊課務組提交。']
    elif direction['ambiguous']:
        summary='我辨識到問題提及不只一個學系，但尚無法確定轉出與轉入方向。請用「從A系轉入B系」說明，避免引用相反學系的甄選條件。'
        steps=['請補充目前就讀的學系。','請補充希望轉入的學系。']
        status='needs_clarification'
    elif dest and dest['type']=='historical_name':
        summary=f'你提到「{dest["name"]}」，這是舊系名。115學年度已有「事業與資訊經營學系」，請確認擬轉入的是新學系，不能直接沿用舊系所規定。'
        steps=['先核對目前系所名稱及擬轉入年級。','確認後再查詢對應學年度官方 PDF。']
        status='needs_clarification'
        sources.insert(0,_source(criteria))
    elif dest:
        sources.insert(0,_source(criteria))
        relation=f'從{direction["from_name"]}轉入{dest["name"]}' if direction['from_name'] and direction['from']!=dest['id'] else f'轉入{dest["name"]}'
        reqs='；'.join(t.rstrip('。；') for t in dest['requirements'])+'。'
        summary=f'你詢問的是「{relation}」，因此應以「{dest["name"]}」的轉入規定為準，不能使用原學系的轉入條件。依115學年度官方表：{reqs}'
        steps=['以擬轉入的 '+dest['name']+' 為準核對 115 學年度轉系規定。',
               '依學生轉系辦法準備申請書、歷年成績單及必要資料。',
               '確認公告期限、擬轉入年級和學分抵免，依校方程序送件。']
        if dest['id']=='bim':
            next_questions=['轉入事資系需要準備哪些資料？','轉系申請書在哪裡下載？']
    elif direction['from'] and not dest:
        summary=f'我知道你目前從「{direction["from_name"]}」考慮轉系，但你還沒有說明想轉入哪個學系。不同目標學系甄選條件不同，請補充「想轉入的學系」。'
        steps=['請告訴我想轉入的學系，例如：「從資工系轉入事資系」。']
        status='needs_clarification'
    elif not direction['mentioned'] and any(x in q for x in ('115學年度','115 年度')):
        summary='115學年度各學系轉系規定依目標學系而異，請提供擬轉入的學系名稱。'
        sources.insert(0,_source(criteria))
        steps=['確認擬轉入學系，才能查詢對應的轉入條件。']
        status='needs_clarification'
    if any(t in q for t in ('我可以','我符合','一定會過','保證','我能不能')):
        tip='僅能說明公開規定，無法核實個人成績、排名或保證錄取。'+tip
    brief, points, notice = None, [], ''
    if status == 'needs_clarification':
        if year is not None and year != rules['academic_year']:
            brief = f'目前只有115學年度的轉入條件，不能直接用於{year}學年度。請查對應年度公告。'
        elif dest and dest['type'] == 'historical_name':
            brief = f'「{dest["name"]}」是舊系名，請先確認目前想轉入的學系。'
        else:
            brief = '請告訴我想轉入哪個學系，例如「從資工系轉入事資系」。'
    elif _needs_deadline(q):
        brief = '目前無法確認是否仍在受理，請核對當年度轉系公告的申請期限。'
    elif any(t in q for t in ('申請書','表單','下載','準備什麼','繳交','文件')):
        if re.search(r'哪裡|下載|表單', q) and not re.search(r'準備|文件|繳交', q):
            brief = '轉系申請書可從下方官方來源下載。'
        else:
            brief = '通常須準備轉系申請書、歷年成績單及擬轉入學系要求的附件。'
        notice = '原表單為先前版本，請核對最新版及當年度期限。'
    elif dest:
        if dest['type'] == 'general_policy':
            brief = f'115學年度轉入{dest["name"]}，依《大同大學學生轉系辦法》辦理。'
        else:
            brief = f'115學年度轉入{dest["name"]}，需符合以下條件：'
            points = dest['requirements']
    else:
        brief = '確認轉入學系條件後，備妥資料，依公告期限向註冊課務組提出申請。'
        notice = '原則上須修業滿一年；休學期間不得申請。'
    return {'answer':summary,'summary':summary,'steps':steps,'next':next_questions,
            'brief_summary':brief, 'brief_points':points, 'brief_notice':notice,
            'tip':tip,'status':status,'evidence_status':'reviewed_snapshot_not_live',
            'verified_by_school':False,'role':role,'sources':sources,
            'transfer_direction':direction,'academic_year':year or rules['academic_year'],
            'demo_topic':'transfer','snapshot_date':'2026-11-24'}
