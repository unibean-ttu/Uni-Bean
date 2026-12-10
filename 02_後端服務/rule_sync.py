"""校務法規系統（https://tturule.ttu.edu.tw/rulelist/）同步。

- 只存取 tturule.ttu.edu.tw；每次請求間隔至少 1 秒，每次同步有頁數上限，不對校方主機做無上限請求。
- 依單位清單收集法規，再逐篇讀取全文（HTML，不需 PDF）。
- 修法沿革（「民國…年…月…日 …通過」）不存入正文，只取最新一次日期作為文件日期。
- 長法規依「第 X 條」或「一、」等條目切成約 1400 字一段，各存成一筆文件，標題註明條次；
  引用網址指回法規原文頁（第 2 段起加上 #p2 等片段以區分）。
- 內容未變更就不重寫；官方清單已移除的法規標為停用（不刪除資料，可復原）。
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .registry import university_host

RULE_HOST = 'tturule.ttu.edu.tw'
INDEX_URL = 'https://tturule.ttu.edu.tw/rulelist/index.php'
SOURCE_NAME = '校務法規系統'
SOURCE_CODE = 'SEED-07'
LABEL = 'rule'
USER_AGENT = "UniBeanAcademicProject/1.0 (public university regulation reader; contact site administrator for opt-out)"
MAX_BYTES = 2_000_000
MAX_PDF_BYTES = 5_000_000
CHUNK_CHARS = 1400

_space = re.compile(r'[ \t　\xa0]+')
_HISTORY = re.compile(r'^民國\s*(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日')
# 條目開頭：第一條、第 12 條、第一章、第二篇、第三節、一、（一）、(一)
_ARTICLE = re.compile(r'^第\s*[一二三四五六七八九十百零○〇\d]+\s*條(?:之[一二三四五六七八九十\d]+)?')
_HEADING = re.compile(r'^(?:第\s*[一二三四五六七八九十百零○〇\d]+\s*[章篇節條]|[一二三四五六七八九十]+、|[（(][一二三四五六七八九十]+[)）]|\d+[.、])')


def allowed(url: str) -> bool:
    try:
        return university_host(url) and urlparse(url).hostname == RULE_HOST
    except ValueError:
        return False


class RuleClient:
    """固定主機、不跟隨外部轉址、限制大小、請求間隔。"""

    def __init__(self, delay: float = 1.0):
        self.delay = max(1.0, delay)
        self._last = 0.0
        self.client = httpx.Client(timeout=httpx.Timeout(15, connect=5), follow_redirects=False,
                                   headers={'User-Agent': USER_AGENT, 'Accept': 'text/html'}, trust_env=True)
        self.requests = 0

    def get_bytes(self, url: str, cap: int = MAX_BYTES) -> tuple[bytes, str | None]:
        for _ in range(3):
            if not allowed(url):
                raise ValueError('不是校務法規系統網址')
            wait = self.delay - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests += 1
            with self.client.stream('GET', url) as r:
                if r.status_code in (301, 302, 303, 307, 308):
                    url = urljoin(url, r.headers.get('location', ''))
                    continue
                r.raise_for_status()
                payload = bytearray()
                for chunk in r.iter_bytes():
                    payload.extend(chunk)
                    if len(payload) > cap:
                        raise ValueError('檔案過大')
                return bytes(payload), r.charset_encoding
        raise ValueError('轉址次數過多')

    def get(self, url: str) -> str:
        payload, charset = self.get_bytes(url)
        return payload.decode(charset or 'utf-8', 'replace')

    def pdf_text(self, url: str) -> str:
        """下載法規系統上的 PDF 附件（最多 5 MB、20 頁）並擷取文字；掃描檔回傳空字串，不猜內容。"""
        from io import BytesIO
        from pypdf import PdfReader
        payload, _ = self.get_bytes(url, cap=MAX_PDF_BYTES)
        if not payload.startswith(b'%PDF-'):
            return ''
        reader = PdfReader(BytesIO(payload), strict=False)
        text = '\n'.join((p.extract_text() or '') for p in reader.pages[:20])
        text = re.sub(r'(?:[.．·…]\s*){4,}', ' ', text)
        return text if len(re.findall(r'[㐀-鿿]', text)) >= 40 else ''

    def close(self):
        self.client.close()


def list_units(html: str) -> list[tuple[str, str]]:
    soup = BeautifulSoup(html, 'html.parser')
    out, seen = [], set()
    for a in soup.select('a[href*="index.php?unit="]'):
        url = urljoin(INDEX_URL, a['href'])
        name = a.get_text(' ', strip=True)
        if name and url not in seen and allowed(url):
            seen.add(url)
            out.append((name, url))
    return out


def list_rules(html: str, base: str) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, 'html.parser')
    out = []
    for a in soup.select('a[href*="showcontent.php?rid="]'):
        url = urljoin(base, a['href']).split('#', 1)[0]
        m = re.search(r'rid=(\d+)', url)
        title = _space.sub(' ', a.get_text(' ', strip=True)).strip()
        if m and title and allowed(url):
            out.append({'rid': m.group(1), 'title': title,
                        'url': f'https://{RULE_HOST}/rulelist/showcontent.php?rid={m.group(1)}'})
    return out


def _roc_to_iso(y: str, mo: str, d: str) -> str | None:
    try:
        return date(int(y) + 1911, int(mo), int(d)).isoformat()
    except ValueError:
        return None


def parse_rule(html: str) -> dict[str, Any]:
    """回傳 {title, date, history_count, body}；body 為條文（不含修法沿革與附件清單）。"""
    soup = BeautifulSoup(html, 'html.parser')
    main = soup.select_one('td.main') or soup.body
    if main is None:
        return {'title': '', 'date': None, 'history_count': 0, 'body': ''}
    for bad in main(['script', 'style']):
        bad.decompose()
    lines = [_space.sub(' ', ln).strip() for ln in main.get_text('\n').split('\n')]
    lines = [ln for ln in lines if ln]
    title = lines[0] if lines else ''
    dates, body_lines, started = [], [], False
    for ln in lines[1:]:
        if ln.startswith('附件檔案'):
            break
        if not started:
            if ln == '回上一頁':
                continue
            m = _HISTORY.match(ln)
            if m:
                iso = _roc_to_iso(*m.groups())
                if iso:
                    dates.append(iso)
                continue
            started = True
        body_lines.append(ln)
    # 條目內的斷行（HTML 排版造成）接回同一段；條目、章節開頭另起一行。
    merged: list[str] = []
    for ln in body_lines:
        if not merged or _HEADING.match(ln):
            merged.append(ln)
        else:
            merged[-1] += ln if re.match(r'[㐀-鿿（(，。、；：]', ln) else ' ' + ln
    body = '\n'.join(merged).strip()
    if re.fullmatch(r'[（(]?\s*詳見附[檔件]\s*[)）]?', body):
        body = ''
    # 附件：「檔名.pdf」後接下載按鈕（ruledl.php，圖示 alt 含「附件」）；修法沿革的舊版連結不算。
    attachments = []
    for a in main.select('a[href*="ruledl.php"]'):
        if not a.select_one('img[alt*="附件"]'):
            continue
        prev = a.previous_sibling
        name = _space.sub(' ', str(prev) if prev and isinstance(prev, str) else '').strip()
        url = urljoin(f'https://{RULE_HOST}/rulelist/', a['href'])
        if allowed(url):
            attachments.append({'url': url, 'name': name})
    return {'title': title, 'date': max(dates) if dates else None,
            'history_count': len(dates), 'body': body, 'attachments': attachments}


def _article_no(line: str) -> str | None:
    m = _ARTICLE.match(line)
    return re.sub(r'\s+', '', m.group()) if m else None


def chunk_body(body: str, size: int = CHUNK_CHARS) -> list[dict[str, Any]]:
    """依段落累積到約 size 字切段；單一段落過長時再依句號切。回傳 [{text, first, last}]。"""
    paras: list[str] = []
    for p in body.split('\n'):
        while len(p) > size:
            cut = p.rfind('。', 0, size)
            cut = cut + 1 if cut > size // 3 else size
            paras.append(p[:cut])
            p = p[cut:]
        if p:
            paras.append(p)
    chunks: list[dict[str, Any]] = []
    cur: list[str] = []
    for p in paras:
        if cur and sum(len(x) for x in cur) + len(p) > size:
            chunks.append(cur)
            cur = []
        cur.append(p)
    if cur:
        chunks.append(cur)
    out = []
    for parts in chunks:
        arts = [a for a in (_article_no(x) for x in parts) if a]
        out.append({'text': '\n'.join(parts), 'first': arts[0] if arts else None, 'last': arts[-1] if arts else None})
    return out


def build_items(rule: dict[str, str], parsed: dict[str, Any], unit: str) -> list[dict[str, Any]]:
    title = parsed['title'] or rule['title']
    chunks = chunk_body(parsed['body'])
    items = []
    for n, ch in enumerate(chunks, 1):
        url = rule['url'] if n == 1 else f"{rule['url']}#p{n}"
        if len(chunks) == 1:
            t = title
        elif ch['first'] and ch['last'] and ch['first'] != ch['last']:
            t = f"{title}（{ch['first']}至{ch['last']}）"
        elif ch['first']:
            t = f"{title}（{ch['first']}）"
        else:
            t = f"{title}（第 {n}／{len(chunks)} 段）"
        text = ch['text']
        items.append({'id': hashlib.sha256(url.encode()).hexdigest()[:18], 'title': t[:160], 'url': url,
                      'source': f'{SOURCE_NAME}（{unit}）' if unit else SOURCE_NAME,
                      'source_code': SOURCE_CODE, 'label': LABEL, 'date': parsed['date'],
                      'summary': re.sub(r'\s+', ' ', text)[:240], 'text': text})
    return items


def _ensure_table(con):
    con.execute("""CREATE TABLE IF NOT EXISTS rule_pages(
        rid TEXT PRIMARY KEY, title TEXT NOT NULL, unit TEXT, url TEXT NOT NULL,
        parts INTEGER NOT NULL DEFAULT 0, content_hash TEXT, rule_date TEXT,
        status TEXT NOT NULL DEFAULT 'listed', checked_at TEXT, listed_at TEXT NOT NULL)""")


def sync_rules(store, page_limit: int = 40, delay: float = 1.0, units: list[str] | None = None,
               log=print) -> dict[str, Any]:
    """讀取法規清單，再最多抓 page_limit 篇全文寫入 store。回傳統計。"""
    page_limit = max(0, min(400, int(page_limit)))
    stamp = datetime.now(timezone.utc).isoformat()
    client = RuleClient(delay)
    report: dict[str, Any] = {'units': 0, 'listed': 0, 'new_listed': 0, 'fetched': 0, 'saved_rules': 0,
                              'unchanged': 0, 'empty': 0, 'errors': [], 'disabled': 0, 'chunks_saved': 0}
    try:
        unit_links = list_units(client.get(INDEX_URL))
        if units:
            unit_links = [u for u in unit_links if any(k in u[0] or k in u[1] for k in units)]
        listed: dict[str, dict[str, str]] = {}
        for name, url in unit_links:
            try:
                for r in list_rules(client.get(url), url):
                    listed.setdefault(r['rid'], {**r, 'unit': name})
            except Exception as exc:
                report['errors'].append(f'{name} 清單：{type(exc).__name__}')
        report['units'] = len(unit_links)
        report['listed'] = len(listed)
        if not listed:
            report['errors'].append('法規清單為空，未更新任何資料')
            return report

        with store.lock, store.connect() as con:
            _ensure_table(con)
            known = {r['rid']: dict(r) for r in con.execute('SELECT * FROM rule_pages')}
            for rid, r in listed.items():
                if rid not in known:
                    report['new_listed'] += 1
                con.execute("""INSERT INTO rule_pages(rid,title,unit,url,listed_at,status) VALUES(?,?,?,?,?,'listed')
                    ON CONFLICT(rid) DO UPDATE SET title=excluded.title,unit=excluded.unit,url=excluded.url,
                    listed_at=excluded.listed_at,
                    status=CASE WHEN rule_pages.status='removed' THEN 'listed' ELSE rule_pages.status END""",
                            (rid, r['title'], r['unit'], r['url'], stamp))
            # 只有在完整讀取所有單位清單（未指定單位、沒有清單錯誤）時，才判定「官方已移除」。
            removed = []
            if not units and not report['errors']:
                removed = [rid for rid in known if rid not in listed and known[rid]['status'] != 'removed']
            for rid in removed:
                con.execute("UPDATE rule_pages SET status='removed' WHERE rid=?", (rid,))
                for (doc_id,) in con.execute('SELECT id FROM notices WHERE url=? OR url LIKE ?',
                                             (known[rid]['url'], known[rid]['url'] + '#p%')).fetchall():
                    con.execute("""INSERT INTO document_reviews(document_id,status,note,reviewed_at,reviewed_by)
                        VALUES(?,'disabled','官方法規系統已無此法規（自動停用，可復原）',?,'rule_sync')
                        ON CONFLICT(document_id) DO UPDATE SET status='disabled',
                        note='官方法規系統已無此法規（自動停用，可復原）',reviewed_at=excluded.reviewed_at,
                        reviewed_by='rule_sync'""", (doc_id, stamp))
                    report['disabled'] += 1
            # 優先順序：從未抓過 → 最久沒檢查
            order = con.execute("""SELECT rid,title,unit,url,content_hash,parts FROM rule_pages
                WHERE status!='removed' ORDER BY CASE WHEN checked_at IS NULL THEN 0 ELSE 1 END, checked_at ASC, rid
                LIMIT ?""", (page_limit,)).fetchall()
            todo = [dict(r) for r in order]

        for r in todo:
            try:
                parsed = parse_rule(client.get(r['url']))
            except Exception as exc:
                report['errors'].append(f"{r['title'][:30]}：{type(exc).__name__}")
                continue
            report['fetched'] += 1
            checked = datetime.now(timezone.utc).isoformat()
            if len(parsed['body']) < 40:
                # 網頁只寫「詳見附檔」：改讀法規系統上的 PDF 附件（.odt/.doc 不處理）。
                for att in parsed.get('attachments', []):
                    if not att['name'].lower().endswith('.pdf'):
                        continue
                    try:
                        pdf = client.pdf_text(att['url'])
                    except Exception:
                        continue
                    if pdf:
                        lines = [_space.sub(' ', ln).strip() for ln in pdf.split('\n')]
                        merged: list[str] = []
                        for ln in (x for x in lines if x):
                            if not merged or _HEADING.match(ln):
                                merged.append(ln)
                            else:
                                merged[-1] += ln if re.match(r'[㐀-鿿（(，。、；：]', ln) else ' ' + ln
                        parsed['body'] = f"【附件 PDF：{att['name']}】\n" + '\n'.join(merged)
                        report['from_pdf'] = report.get('from_pdf', 0) + 1
                        break
            if len(parsed['body']) < 40:
                report['empty'] += 1
                with store.lock, store.connect() as con:
                    con.execute("UPDATE rule_pages SET checked_at=?, status='empty' WHERE rid=?", (checked, r['rid']))
                continue
            digest = hashlib.sha256((parsed['title'] + '\n' + parsed['body']).encode()).hexdigest()
            if digest == r['content_hash']:
                report['unchanged'] += 1
                with store.lock, store.connect() as con:
                    con.execute("UPDATE rule_pages SET checked_at=?, status='ok' WHERE rid=?", (checked, r['rid']))
                continue
            items = build_items(r, parsed, r['unit'])
            store.save_batch(items)
            report['saved_rules'] += 1
            report['chunks_saved'] += len(items)
            with store.lock, store.connect() as con:
                # 新版段數變少：刪除多出來的舊段落（同一法規、同一網址前綴）。
                for n in range(len(items) + 1, (r['parts'] or 0) + 1):
                    old_id = hashlib.sha256(f"{r['url']}#p{n}".encode()).hexdigest()[:18]
                    con.execute('DELETE FROM notices WHERE id=?', (old_id,))
                    con.execute('DELETE FROM notice_fts WHERE id=?', (old_id,))
                con.execute("""UPDATE rule_pages SET checked_at=?, status='ok', parts=?, content_hash=?, rule_date=?
                    WHERE rid=?""", (checked, len(items), digest, parsed['date'], r['rid']))
            log(f"  法規：{parsed['title'][:40]}（{len(items)} 段，最新修訂 {parsed['date'] or '未標示'}）")
        with store.lock, store.connect() as con:
            row = con.execute("""SELECT COUNT(*) total, SUM(checked_at IS NULL) pending, SUM(status='ok') ok
                FROM rule_pages WHERE status!='removed'""").fetchone()
            report['total_rules'] = row[0]
            report['not_yet_fetched'] = row[1] or 0
            report['rule_documents'] = con.execute("SELECT COUNT(*) FROM notices WHERE label='rule'").fetchone()[0]
    finally:
        report['requests'] = client.requests
        client.close()
    return report
