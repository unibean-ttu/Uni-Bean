"""Uni-Bean v1.0 匿名使用統計。

只保存「每日聚合計數」：日期(UTC)、事件、身分、主題、結果、次數、處理時間總和、附引用次數。
不保存問題原文、姓名、學號、IP、音訊、逐字稿、收藏內容、聊天歷史或任何個人識別碼。
- 保留最近 90 天（RETENTION_DAYS），較舊的聚合列在寫入時清除。
- 環境變數 UNIBEAN_USAGE_STATS=0 會停止新增統計，不刪除既有資料。
- 次數不等於不重複使用者；引用比例不等於正確率。
"""
from __future__ import annotations

import csv
import io
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RETENTION_DAYS = 90
PUBLIC_EVENTS = ('voice_input', 'read_aloud', 'favorite_saved', 'font_changed',
                 'map_route', 'directory_search')
SERVER_EVENTS = ('chat', 'follow_up')
EVENTS = SERVER_EVENTS + PUBLIC_EVENTS
EVENT_LABELS = {
    'chat': '智慧問答', 'follow_up': '延續提問', 'voice_input': '語音輸入',
    'read_aloud': '朗讀', 'favorite_saved': '收藏', 'font_changed': '字體切換',
    'map_route': '開啟導航', 'directory_search': '行政資訊搜尋',
}
ROLES = ('student', 'new', 'alumni', 'teacher', 'parent', 'visitor')
# 需要使用者或管理者留意的回答結果；不等於「答錯」。
ATTENTION_OUTCOMES = ('no_evidence', 'mismatch', 'needs_clarification', 'error')
OUTCOME_LABELS = {
    'official_retrieval': '官方文件檢索', 'official_guidance': '官方指引卡',
    'official_directory': '官方單位入口', 'ai_grounded': 'AI 整理（附來源）',
    'small_talk': '一般對話引導', 'restricted': '個人資料（拒絕查詢）',
    'needs_clarification': '需補充條件', 'mismatch': '身分或年度不符',
    'no_evidence': '查無足夠資料', 'error': '系統錯誤', 'ok': '完成',
}
_lock = threading.RLock()
_last_prune = ''
_rate: dict[str, list[float]] = {}


def enabled() -> bool:
    return os.getenv('UNIBEAN_USAGE_STATS', '1') != '0'


def db_file() -> Path:
    # 與管理端共用同一個 SQLite；測試可 monkeypatch admin.DB_FILE。
    from . import admin
    return Path(admin.DB_FILE)


def connect():
    path = db_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=15000')
    con.execute('''CREATE TABLE IF NOT EXISTS usage_daily(
        day TEXT NOT NULL, event TEXT NOT NULL, role TEXT NOT NULL,
        topic TEXT NOT NULL, outcome TEXT NOT NULL,
        count INTEGER NOT NULL DEFAULT 0,
        latency_sum_ms INTEGER NOT NULL DEFAULT 0,
        cited_count INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY(day,event,role,topic,outcome))''')
    return con


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _norm(value, allowed=None, default='unknown', limit=32) -> str:
    text = str(value or '').strip()[:limit]
    if not text or not all(c.isalnum() or c in '_-' for c in text):
        return default
    if allowed is not None and text not in allowed:
        return default
    return text


def record(event: str, role: str = 'unknown', topic: str = 'none', outcome: str = 'ok',
           latency_ms: float = 0, cited: bool = False) -> bool:
    """寫入一筆聚合計數。失敗時靜默略過，絕不影響問答。"""
    global _last_prune
    if not enabled() or event not in EVENTS:
        return False
    row = (_today(), event, _norm(role, ROLES), _norm(topic, default='none'),
           _norm(outcome, default='ok'), max(0, int(latency_ms or 0)), 1 if cited else 0)
    try:
        with _lock:
            con = connect()
            try:
                with con:
                    con.execute('''INSERT INTO usage_daily(day,event,role,topic,outcome,count,latency_sum_ms,cited_count)
                        VALUES(?,?,?,?,?,1,?,?) ON CONFLICT(day,event,role,topic,outcome) DO UPDATE SET
                        count=count+1, latency_sum_ms=latency_sum_ms+excluded.latency_sum_ms,
                        cited_count=cited_count+excluded.cited_count''', row)
                    if _last_prune != row[0]:
                        cutoff = (datetime.now(timezone.utc).date() - timedelta(days=RETENTION_DAYS)).isoformat()
                        con.execute('DELETE FROM usage_daily WHERE day < ?', (cutoff,))
                        _last_prune = row[0]
            finally:
                con.close()
        return True
    except sqlite3.Error:
        return False


def allow_public(client_key: str, limit: int = 60, window: float = 60.0) -> bool:
    """公開事件 API 的基本速率限制；只在記憶體暫存，不寫入 IP。"""
    now = time.monotonic()
    with _lock:
        hits = [t for t in _rate.get(client_key, []) if now - t < window]
        if len(hits) >= limit:
            _rate[client_key] = hits
            return False
        hits.append(now)
        _rate[client_key] = hits
        if len(_rate) > 5000:
            _rate.clear()
        return True


def _range(days: int):
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days - 1)
    return start, end


def summary(days: int = 30) -> dict:
    days = days if days in (7, 30, 90) else 30
    start, end = _range(days)
    con = connect()
    try:
        rows = [dict(r) for r in con.execute(
            'SELECT * FROM usage_daily WHERE day BETWEEN ? AND ?', (start.isoformat(), end.isoformat()))]
        fb_status = {r['status']: r['n'] for r in con.execute(
            'SELECT status, COUNT(*) AS n FROM user_feedback GROUP BY status')} if _has_table(con, 'user_feedback') else {}
        fb_type = {r['type']: r['n'] for r in con.execute(
            'SELECT type, COUNT(*) AS n FROM user_feedback GROUP BY type')} if _has_table(con, 'user_feedback') else {}
    finally:
        con.close()
    chats = [r for r in rows if r['event'] == 'chat']
    chat_total = sum(r['count'] for r in chats)
    cited = sum(r['cited_count'] for r in chats)
    latency = sum(r['latency_sum_ms'] for r in chats)
    attention = sum(r['count'] for r in chats if r['outcome'] in ATTENTION_OUTCOMES)

    def group(items, key):
        out: dict[str, int] = {}
        for r in items:
            out[r[key]] = out.get(r[key], 0) + r['count']
        return sorted(({'key': k, 'count': v} for k, v in out.items()), key=lambda x: -x['count'])

    daily = {}
    for r in chats:
        daily[r['day']] = daily.get(r['day'], 0) + r['count']
    trend = [{'day': (start + timedelta(days=i)).isoformat(),
              'count': daily.get((start + timedelta(days=i)).isoformat(), 0)} for i in range(days)]
    from .intent_router import TOPIC_LABELS
    from .quality import ROLE_NAMES
    topics = group(chats, 'topic')
    for t in topics:
        t['label'] = TOPIC_LABELS.get(t['key'], t['key'])
    roles = group(chats, 'role')
    for t in roles:
        t['label'] = ROLE_NAMES.get(t['key'], '未指定')
    outcomes = group(chats, 'outcome')
    for t in outcomes:
        t['label'] = OUTCOME_LABELS.get(t['key'], t['key'])
        t['attention'] = t['key'] in ATTENTION_OUTCOMES
    interactions = group([r for r in rows if r['event'] != 'chat'], 'event')
    for t in interactions:
        t['label'] = EVENT_LABELS.get(t['key'], t['key'])
    return {
        'days': days, 'timezone': 'UTC', 'start': start.isoformat(), 'end': end.isoformat(),
        'stats_enabled': enabled(), 'retention_days': RETENTION_DAYS,
        'chat_total': chat_total,
        'cited_ratio': round(cited / chat_total, 4) if chat_total else None,
        'avg_latency_ms': round(latency / chat_total, 1) if chat_total else None,
        'attention_total': attention,
        'trend': trend, 'topics': topics, 'roles': roles, 'outcomes': outcomes,
        'interactions': interactions,
        'feedback': {'by_status': fb_status, 'by_type': fb_type,
                     'total': sum(fb_status.values()), 'scope': 'all_time'},
        'notice': '匿名聚合統計：次數不等於不重複使用者；引用比例不等於正確率；需留意問答不等於錯誤數；處理時間為伺服器端本機時間。回饋統計為全部案件，不受期間篩選。',
    }


def _has_table(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def export_csv(days: int = 30) -> str:
    days = days if days in (7, 30, 90) else 30
    start, end = _range(days)
    con = connect()
    try:
        rows = con.execute('''SELECT day,event,role,topic,outcome,count,latency_sum_ms,cited_count
            FROM usage_daily WHERE day BETWEEN ? AND ? ORDER BY day,event,role,topic,outcome''',
                           (start.isoformat(), end.isoformat())).fetchall()
    finally:
        con.close()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['日期(UTC)', '事件', '身分', '主題', '回答結果', '次數', '處理時間總和(ms)', '附官方引用次數'])
    for r in rows:
        writer.writerow([r['day'], EVENT_LABELS.get(r['event'], r['event']), r['role'], r['topic'],
                         r['outcome'], r['count'], r['latency_sum_ms'], r['cited_count']])
    return '﻿' + buf.getvalue()
