"""Uni-Bean 本機管理端：認證、文件審核、來源同步、使用者回饋。

管理員密碼必須由維護者透過「設定管理員密碼.py」產生，不含任何預設密碼。
管理員行為不代表校方官方審核；reviewed 表示系統維護人員人工查閱。
"""
from __future__ import annotations

import hashlib
import json
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
DB_FILE = Path(os.getenv('UNIBEAN_DB', str(ROOT / '03_校務資料庫' / '校網資料.sqlite3')))
router = APIRouter()
_lock = threading.RLock()
_login_errors: dict[str, list[float]] = {}
SESSION_TTL = 8 * 3600
ITERATIONS = 310000


def db_connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_FILE, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=15000')
    return con


def initialize():
    with _lock, db_connect() as con:
        con.executescript('''
          CREATE TABLE IF NOT EXISTS admin_accounts(
            username TEXT PRIMARY KEY, salt TEXT NOT NULL,
            password_hash TEXT NOT NULL, updated_at TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS admin_sessions(
            token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
            csrf_token TEXT NOT NULL, expires_at INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS document_reviews(
            document_id TEXT PRIMARY KEY, status TEXT NOT NULL DEFAULT 'pending',
            note TEXT NOT NULL DEFAULT '', reviewed_at TEXT, reviewed_by TEXT);
          CREATE TABLE IF NOT EXISTS document_screenings(
            document_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
            eligible INTEGER NOT NULL, reasons TEXT NOT NULL,
            screened_at TEXT NOT NULL, screened_by TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS user_feedback(
            id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL,
            type TEXT NOT NULL, content TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', admin_reply TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS admin_audit(
            id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL,
            action TEXT NOT NULL, target TEXT NOT NULL,
            created_at TEXT NOT NULL);
        ''')


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def password_digest(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, ITERATIONS).hex()


def configure_admin(password: str, username: str = 'admin'):
    if len(password) < 12 or len(password) > 128:
        raise ValueError('管理員密碼至少 12 字元，至多 128 字元。')
    if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_-]{2,31}', username):
        raise ValueError('帳號格式不正確。')
    initialize()
    salt = secrets.token_bytes(32)
    with _lock, db_connect() as con:
        con.execute('INSERT OR REPLACE INTO admin_accounts(username,salt,password_hash,updated_at) VALUES(?,?,?,?)',
                    (username, salt.hex(), password_digest(password, salt), timestamp()))
        con.execute('DELETE FROM admin_sessions WHERE username=?', (username,))


def require_user(request: Request) -> str:
    token = request.cookies.get('unibean_admin_session', '')
    if not token:
        raise HTTPException(401, '請先登入管理後臺')
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock, db_connect() as con:
        session = con.execute('SELECT username,csrf_token,expires_at FROM admin_sessions WHERE token_hash=?',
                              (digest,)).fetchone()
        if not session or session['expires_at'] < int(time.time()):
            raise HTTPException(401, '登入已逾時，請重新登入')
    request.state.admin_csrf = session['csrf_token']
    request.state.admin_token_hash = digest
    return session['username']


def require_write(request: Request, username: str = Depends(require_user)) -> str:
    # JSON-only + CSRF header: ordinary third-party HTML forms cannot mutate admin records.
    token = request.headers.get('x-csrf-token', '')
    if not hmac.compare_digest(token, request.state.admin_csrf):
        raise HTTPException(403, '管理操作驗證失敗，請重新整理頁面')
    origin = request.headers.get('origin')
    if origin:
        from urllib.parse import urlsplit
        p, own = urlsplit(origin), urlsplit(str(request.base_url))
        if p.scheme != own.scheme or p.netloc.lower() != own.netloc.lower():
            raise HTTPException(403, '不允許跨網站管理操作')
    return username


def audit(con, username: str, action: str, target: str):
    con.execute('INSERT INTO admin_audit(username,action,target,created_at) VALUES(?,?,?,?)',
                (username, action[:60], target[:160], timestamp()))


class LoginBody(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class ReviewBody(BaseModel):
    status: Literal['pending', 'reviewed', 'disabled']
    note: str = Field(default='', max_length=1000)


class BatchReviewBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=30)
    confirmed: bool = False


def document_fingerprint(row) -> str:
    """內容（標題、網址、來源、日期、摘要、正文）改變才讓初審失效。
    不含 fetched_at：只是重新同步、內容未變時，保留既有初審紀錄。"""
    fields = ('id', 'title', 'url', 'source', 'date', 'summary', 'text')
    payload = [str(row[k] or '') for k in fields]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode('utf-8')).hexdigest()


def screen_document(row, possible_duplicate: bool = False) -> list[str]:
    """Offline quality gate only. NOT a content or university approval."""
    reasons = []
    url = str(row['url'] or '').strip()
    try:
        parsed = urlsplit(url)
        valid_host = (parsed.hostname == 'ttu.edu.tw' or
                      bool(parsed.hostname and parsed.hostname.endswith('.ttu.edu.tw')))
        valid_url = (parsed.scheme == 'https' and valid_host and
                     not parsed.username and not parsed.password and
                     parsed.port in (None, 443))
    except ValueError:
        valid_url = False
    if not valid_url:
        reasons.append('官方網址格式或網域不符合規則')
    if len(str(row['title'] or '').strip()) < 6:
        reasons.append('文件標題太短')
    if not str(row['source'] or '').strip():
        reasons.append('缺少來源單位')
    # A summary or a document title is not the full official document body.
    if len(str(row['text'] or '').strip()) < 100:
        reasons.append('尚未取得足夠的文件內文（至少 100 字）')
    raw_date = str(row['date'] or '').strip()
    if not raw_date:
        reasons.append('缺少公告日期')
    else:
        try:
            value = date.fromisoformat(raw_date)
            today = datetime.now(timezone.utc).date()
            if value > today + timedelta(days=1):
                reasons.append('公告日期在未來，請查證')
            if (today - value).days > 730:
                reasons.append('公告已逾兩年，請確認是否仍適用')
        except ValueError:
            reasons.append('公告日期格式需人工檢查')
    if possible_duplicate:
        reasons.append('來源內有疑似重複的標題與日期')
    return reasons


class FeedbackBody(BaseModel):
    type: Literal['回答內容有誤', '資料可能過期', '找不到資訊', '介面使用建議', '其他']
    text: str = Field(min_length=5, max_length=1000)


class FeedbackUpdate(BaseModel):
    status: Literal['pending', 'processing', 'resolved']
    reply: str = Field(default='', max_length=1000)


class SyncBody(BaseModel):
    site: str | None = Field(default=None, max_length=32)


@router.get('/api/admin/status')
def status():
    with db_connect() as con:
        n = con.execute('SELECT COUNT(*) FROM admin_accounts').fetchone()[0]
    return {'configured': n > 0, 'login_url': '/admin'}


@router.post('/api/admin/login')
def login(body: LoginBody, request: Request, response: Response):
    remote = (request.client.host if request.client else 'unknown')[:100]
    now = time.time()
    with _lock:
        history = [t for t in _login_errors.get(remote, []) if now-t < 300]
        if len(history) >= 6:
            raise HTTPException(429, '登入嘗試過多，請稍後再試')
        _login_errors[remote] = history
    with db_connect() as con:
        row = con.execute('SELECT username,salt,password_hash FROM admin_accounts WHERE username=?',
                          (body.username,)).fetchone()
    # A fixed fallback digest avoids short-circuiting completely when the username is wrong.
    salt = bytes.fromhex(row['salt']) if row else b'0'*32
    actual = password_digest(body.password, salt)
    if not row or not hmac.compare_digest(actual, row['password_hash']):
        with _lock:
            _login_errors.setdefault(remote, []).append(now)
        raise HTTPException(401, '帳號或密碼不正確')
    with _lock:
        _login_errors.pop(remote, None)
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(30)
    with _lock, db_connect() as con:
        con.execute('DELETE FROM admin_sessions WHERE expires_at<?', (int(now),))
        con.execute('INSERT INTO admin_sessions(token_hash,username,csrf_token,expires_at) VALUES(?,?,?,?)',
                    (hashlib.sha256(token.encode()).hexdigest(), body.username, csrf, int(now)+SESSION_TTL))
        audit(con, body.username, 'login', 'admin')
    # SameSite strict; HTTPS deployments receive Secure cookies automatically.
    response.set_cookie('unibean_admin_session', token, httponly=True,
                        secure=request.url.scheme == 'https', samesite='strict',
                        max_age=SESSION_TTL, path='/')
    return {'ok': True, 'username': body.username, 'csrf': csrf}


@router.get('/api/admin/session')
def session(request: Request, username: str = Depends(require_user)):
    return {'ok': True, 'username': username, 'csrf': request.state.admin_csrf}


@router.post('/api/admin/logout')
def logout(request: Request, response: Response, username: str = Depends(require_write)):
    with _lock, db_connect() as con:
        con.execute('DELETE FROM admin_sessions WHERE token_hash=?', (request.state.admin_token_hash,))
        audit(con, username, 'logout', 'admin')
    response.delete_cookie('unibean_admin_session', path='/')
    return {'ok': True}


@router.get('/api/admin/overview')
def overview(username: str = Depends(require_user)):
    from . import main as core
    with db_connect() as con:
        pending = con.execute("SELECT COUNT(*) FROM user_feedback WHERE status != 'resolved'").fetchone()[0]
        reviewed = con.execute("SELECT COUNT(*) FROM document_reviews WHERE status='reviewed'").fetchone()[0]
        disabled = con.execute("SELECT COUNT(*) FROM document_reviews WHERE status='disabled'").fetchone()[0]
        feedback_all = con.execute('SELECT COUNT(*) FROM user_feedback').fetchone()[0]
    report = core.coverage()
    return {'documents': core.store.count(), 'directory_count': len(core.OFFICES),
            'sites': len(core.SOURCES), 'checked_sites': report['checked_sites'],
            'successful_sites': report['successful_sites'], 'pending_feedback': pending,
            'feedback_total': feedback_all, 'reviewed_documents': reviewed,
            'disabled_documents': disabled, 'crawling': core._refresh_lock.locked(),
            'quality_target': 0.98, 'quality_measured': None}


@router.get('/api/admin/sources')
def sources(username: str = Depends(require_user)):
    from . import main as core
    return core.coverage()


@router.post('/api/admin/sync')
def sync(body: SyncBody, username: str = Depends(require_write)):
    from . import main as core
    if body.site and body.site not in {s.code for s in core.SOURCES}:
        raise HTTPException(400, '來源代碼不正確')
    # Rate/concurrency limited by core.refresh; operations can take over a minute.
    result = core.refresh(force=True, site_code=body.site)
    with _lock, db_connect() as con:
        audit(con, username, 'sync', body.site or 'all')
    return result


@router.get('/api/admin/documents')
def documents(q: str = Query('', max_length=100), status: str = Query('all'),
              limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
              username: str = Depends(require_user)):
    if status not in {'all','pending','reviewed','disabled'}:
        raise HTTPException(400, '審核狀態無效')
    where, args = [], []
    if q.strip():
        where.append('(n.title LIKE ? OR n.source LIKE ?)')
        args.extend(['%'+q.strip()+'%']*2)
    if status!='all':
        where.append("COALESCE(r.status,'pending')=?")
        args.append(status)
    sql = (' FROM notices n LEFT JOIN document_reviews r ON r.document_id=n.id ' +
           (' WHERE '+' AND '.join(where) if where else ''))
    with db_connect() as con:
        total = con.execute('SELECT COUNT(*)'+sql,args).fetchone()[0]
        rows = con.execute('SELECT n.id,n.title,n.url,n.source,n.date,n.text,n.summary,n.fetched_at,'
                           "COALESCE(r.status,'pending') AS review_status, COALESCE(r.note,'') AS note, "
                           'r.reviewed_at FROM notices n LEFT JOIN document_reviews r ON r.document_id=n.id' +
                           (' WHERE '+' AND '.join(where) if where else '')+
                           ' ORDER BY n.fetched_at DESC LIMIT ? OFFSET ?', args+[limit,offset]).fetchall()
    return {'items': [{**dict(r), 'text': (r['text'] or '')[:1800]} for r in rows], 'total':total}


@router.post('/api/admin/documents/auto-screen')
def automatic_screen(username: str = Depends(require_write)):
    """One-click batch preliminary check; never marks documents as reviewed."""
    max_scan = 1000
    with _lock, db_connect() as con:
        total = con.execute("""SELECT COUNT(*) FROM notices n
          LEFT JOIN document_reviews r ON r.document_id=n.id
          WHERE COALESCE(r.status,'pending')='pending' """).fetchone()[0]
        rows = con.execute("""SELECT n.id,n.title,n.url,n.source,n.date,
          n.summary,n.text,n.fetched_at FROM notices n
          LEFT JOIN document_reviews r ON r.document_id=n.id
          WHERE COALESCE(r.status,'pending')='pending'
          ORDER BY n.fetched_at DESC, n.id LIMIT ?""", (max_scan,)).fetchall()
        # Group by same source/title/date to flag ambiguous duplicates.
        duplicate_counts = {}
        for row in rows:
            key = (str(row['source'] or '').strip(), str(row['title'] or '').strip(), str(row['date'] or '').strip())
            duplicate_counts[key] = duplicate_counts.get(key, 0) + 1
        summary = {'eligible': 0, 'manual_required': 0}
        result = []
        for row in rows:
            key = (str(row['source'] or '').strip(), str(row['title'] or '').strip(), str(row['date'] or '').strip())
            reasons = screen_document(row, duplicate_counts[key] > 1)
            eligible = not reasons
            fingerprint = document_fingerprint(row)
            con.execute("""INSERT INTO document_screenings
              (document_id,fingerprint,eligible,reasons,screened_at,screened_by)
              VALUES(?,?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET
              fingerprint=excluded.fingerprint,eligible=excluded.eligible,
              reasons=excluded.reasons,screened_at=excluded.screened_at,
              screened_by=excluded.screened_by""",
              (row['id'],fingerprint,int(eligible),json.dumps(reasons,ensure_ascii=False),timestamp(),username))
            summary['eligible' if eligible else 'manual_required'] += 1
            if len(result) < 100:
                result.append({'id': row['id'], 'title': row['title'],
                               'source': row['source'], 'url': row['url'],
                               'eligible': eligible, 'reasons': reasons})
        audit(con,username,'document_auto_screen',f"scanned={len(rows)},pass={summary['eligible']}")
    return {'ok': True, 'scanned': len(rows), 'total_pending': total,
            'remaining': max(0,total - len(rows)), **summary, 'items': result,
            'note': '僅執行本地格式、內容長度、日期與疑似重複檢查；不代表官方確認、來源可連線或內容真實。'}


@router.post('/api/admin/documents/batch-reviewed')
def batch_reviewed(body: BatchReviewBody, username: str = Depends(require_write)):
    """Bulk review requires explicit administrator attestation and current screenings."""
    if not body.confirmed:
        raise HTTPException(400, '請先確認已逐份查閱所選官方原文')
    ids = body.ids
    if len(set(ids)) != len(ids) or any(not re.fullmatch('[a-f0-9]{18}', x) for x in ids):
        raise HTTPException(400, '文件 ID 不正確或重複')
    with _lock, db_connect() as con:
        for doc_id in ids:
            row = con.execute("""SELECT n.id,n.title,n.url,n.source,n.date,n.summary,n.text,
               n.fetched_at,COALESCE(r.status,'pending') AS current_status,
               c.fingerprint,c.eligible FROM notices n
               LEFT JOIN document_reviews r ON r.document_id=n.id
               LEFT JOIN document_screenings c ON c.document_id=n.id
               WHERE n.id=?""", (doc_id,)).fetchone()
            if not row or row['current_status'] != 'pending' or row['eligible'] != 1 or \
                    not row['fingerprint'] or row['fingerprint'] != document_fingerprint(row):
                raise HTTPException(409, f'文件 {doc_id} 尚未通過最新初審，或資料已更新，請重新初審')
        for doc_id in ids:
            con.execute("""INSERT INTO document_reviews(document_id,status,note,reviewed_at,reviewed_by)
               VALUES(?,'reviewed',?,?,?) ON CONFLICT(document_id) DO UPDATE SET
               status='reviewed',note=excluded.note,reviewed_at=excluded.reviewed_at,
               reviewed_by=excluded.reviewed_by""",
               (doc_id,'管理員已逐份查閱官方原文並批次標記已檢視；不代表校方正式核實',timestamp(),username))
            audit(con,username,'document_bulk_reviewed',doc_id)
    return {'ok': True, 'reviewed_count': len(ids), 'ids': ids,
            'status': 'reviewed', 'officially_verified': False}


@router.post('/api/admin/documents/{doc_id}/review')
def document_review(doc_id: str, body: ReviewBody, username: str = Depends(require_write)):
    if not re.fullmatch('[a-f0-9]{18}',doc_id):
        raise HTTPException(400, '文件代碼不正確')
    with _lock, db_connect() as con:
        found = con.execute('SELECT id FROM notices WHERE id=?', (doc_id,)).fetchone()
        if not found:
            raise HTTPException(404,'文件不存在')
        con.execute('''INSERT INTO document_reviews(document_id,status,note,reviewed_at,reviewed_by)
         VALUES(?,?,?,?,?) ON CONFLICT(document_id) DO UPDATE SET status=excluded.status,
         note=excluded.note,reviewed_at=excluded.reviewed_at,reviewed_by=excluded.reviewed_by''',
         (doc_id,body.status,body.note,timestamp(),username))
        audit(con,username,'document_'+body.status,doc_id)
    return {'ok':True,'id':doc_id,'status':body.status}


_feedback_hits: dict[str, list[float]] = {}


def _feedback_allowed(remote: str, limit: int = 8, window: float = 600.0) -> bool:
    """基本防灌爆：同一連線來源 10 分鐘最多 8 筆；只在記憶體暫存，不寫入資料庫。"""
    now = time.time()
    with _lock:
        hits = [t for t in _feedback_hits.get(remote, []) if now - t < window]
        if len(hits) >= limit:
            _feedback_hits[remote] = hits
            return False
        hits.append(now)
        _feedback_hits[remote] = hits
        if len(_feedback_hits) > 5000:
            _feedback_hits.clear()
        return True


@router.post('/api/feedback')
def submit_feedback(body: FeedbackBody, request: Request):
    # No identity required, and no private student records collected by design.
    remote = (request.client.host if request.client else 'unknown')[:100]
    if not _feedback_allowed(remote):
        raise HTTPException(429, '回饋送出次數過多，請稍後再試')
    token = secrets.token_urlsafe(30)
    public_id = 'FB-'+secrets.token_hex(5).upper()
    now=timestamp()
    with _lock, db_connect() as con:
        con.execute('''INSERT INTO user_feedback
          (id,token_hash,type,content,status,admin_reply,created_at,updated_at)
          VALUES(?,?,?,?,'pending','',?,?)''',
          (public_id,hashlib.sha256(token.encode()).hexdigest(),body.type,body.text.strip(),now,now))
    return {'ok':True, 'id':public_id, 'tracking_token':token, 'status':'pending', 'created_at':now}


class TrackRequest(BaseModel):
    token: str = Field(min_length=20, max_length=100)


@router.post('/api/feedback/track')
def track_feedback(body: TrackRequest):
    token = body.token
    if not (20 <= len(token) <= 100) or not re.fullmatch(r'[A-Za-z0-9_-]+',token):
        raise HTTPException(404, '沒有這筆回饋')
    with db_connect() as con:
        row = con.execute('SELECT id,type,content,status,admin_reply,created_at,updated_at '
                          'FROM user_feedback WHERE token_hash=?',
                          (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
    if not row:
        raise HTTPException(404,'沒有這筆回饋')
    return dict(row)


@router.get('/api/admin/feedback')
def feedback(status: str = Query('all'), username: str = Depends(require_user)):
    if status not in {'all','pending','processing','resolved'}:
        raise HTTPException(400,'狀態無效')
    with db_connect() as con:
        rows=con.execute('SELECT id,type,content,status,admin_reply,created_at,updated_at FROM user_feedback '
                         + ('' if status=='all' else 'WHERE status=? ')
                         + 'ORDER BY created_at DESC LIMIT 200',
                         () if status=='all' else (status,)).fetchall()
    return {'items':[dict(x) for x in rows]}


@router.post('/api/admin/feedback/{case_id}')
def feedback_update(case_id: str, body: FeedbackUpdate, username: str = Depends(require_write)):
    if not re.fullmatch(r'FB-[A-F0-9]{10}', case_id):
        raise HTTPException(400, '回饋編號不正確')
    with _lock, db_connect() as con:
        found=con.execute('SELECT id FROM user_feedback WHERE id=?',(case_id,)).fetchone()
        if not found:
            raise HTTPException(404,'回饋不存在')
        con.execute('UPDATE user_feedback SET status=?,admin_reply=?,updated_at=? WHERE id=?',
                    (body.status,body.reply.strip(),timestamp(),case_id))
        audit(con,username,'feedback_'+body.status,case_id)
    return {'ok':True,'id':case_id,'status':body.status}


@router.get('/api/admin/audit')
def audit_list(username: str = Depends(require_user)):
    with db_connect() as con:
        rows=con.execute('SELECT username,action,target,created_at FROM admin_audit ORDER BY id DESC LIMIT 100').fetchall()
    return {'items':[dict(r) for r in rows]}


# ---------- 匿名使用統計（只存每日聚合，不存原文與個資） ----------

class UsageEvent(BaseModel):
    event: str = Field(min_length=3, max_length=32)
    role: str = Field(default='unknown', max_length=24)
    topic: str = Field(default='none', max_length=32)


@router.post('/api/usage/event')
def usage_event(body: UsageEvent, request: Request):
    from . import usage_analytics as ua
    if body.event not in ua.PUBLIC_EVENTS:
        raise HTTPException(400, '不支援的事件類型')
    remote = (request.client.host if request.client else 'unknown')[:100]
    if not ua.allow_public(remote):
        raise HTTPException(429, '事件送出過於頻繁')
    saved = ua.record(body.event, role=body.role, topic=body.topic)
    return {'ok': True, 'recorded': saved}


@router.get('/api/admin/analytics')
def analytics(days: int = Query(30), username: str = Depends(require_user)):
    from . import usage_analytics as ua
    if days not in (7, 30, 90):
        raise HTTPException(400, '期間僅支援 7、30、90 天')
    return ua.summary(days)


@router.get('/api/admin/analytics/export')
def analytics_export(days: int = Query(30), username: str = Depends(require_user)):
    from . import usage_analytics as ua
    if days not in (7, 30, 90):
        raise HTTPException(400, '期間僅支援 7、30、90 天')
    content = ua.export_csv(days)
    with _lock, db_connect() as con:
        audit(con, username, 'analytics_export', f'{days}d')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d')
    return Response(content.encode('utf-8'), media_type='text/csv; charset=utf-8',
                     headers={'Content-Disposition': f'attachment; filename="unibean_usage_{days}d_{stamp}.csv"',
                              'Cache-Control': 'no-store'})


initialize()
