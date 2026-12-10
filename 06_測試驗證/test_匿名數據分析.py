"""匿名數據分析：只存每日聚合；管理員才能查詢與匯出；不保存問題原文。"""
import importlib
import sqlite3

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path, monkeypatch):
    core = importlib.import_module('02_後端服務.main')
    admin = importlib.import_module('02_後端服務.admin')
    ua = importlib.import_module('02_後端服務.usage_analytics')
    db = tmp_path / 'analytics.sqlite3'
    monkeypatch.setattr(admin, 'DB_FILE', db)
    monkeypatch.setenv('UNIBEAN_USAGE_STATS', '1')
    monkeypatch.setattr(ua, '_rate', {})
    admin.initialize()
    admin.configure_admin('aVeryStrongPassword2026')
    with TestClient(core.app) as client:
        yield client, db, ua


def login(c):
    r = c.post('/api/admin/login', json={'username': 'admin', 'password': 'aVeryStrongPassword2026'})
    assert r.status_code == 200
    return {'X-CSRF-Token': r.json()['csrf']}


def test_chat_is_aggregated_without_question_text(env):
    c, db, _ = env
    secret = '我從資工系想轉入事資系，需要準備什麼文件？'
    assert c.post('/api/chat', json={'question': secret, 'role': 'student'}).status_code == 200
    assert c.post('/api/chat', json={'question': '你好', 'role': 'new'}).status_code == 200
    with sqlite3.connect(db) as con:
        rows = con.execute('SELECT * FROM usage_daily').fetchall()
        dump = repr(rows) + repr(con.execute('SELECT sql FROM sqlite_master').fetchall())
    assert sum(r[5] for r in rows if r[1] == 'chat') == 2
    assert '資工' not in dump and '你好' not in dump  # 不保存原文
    cols = [r[1] for r in sqlite3.connect(db).execute('PRAGMA table_info(usage_daily)')]
    assert cols == ['day', 'event', 'role', 'topic', 'outcome', 'count', 'latency_sum_ms', 'cited_count']


def test_analytics_requires_admin_and_reports(env):
    c, _, _ = env
    assert c.get('/api/admin/analytics').status_code == 401
    assert c.get('/api/admin/analytics/export').status_code == 401
    c.post('/api/chat', json={'question': '在校生如何申請成績單？', 'role': 'student'})
    c.post('/api/chat', json={'question': '今天籃球冠軍是誰？', 'role': 'visitor'})
    h = login(c)
    data = c.get('/api/admin/analytics?days=7', headers=h).json()
    assert data['chat_total'] == 2 and data['days'] == 7 and data['timezone'] == 'UTC'
    assert len(data['trend']) == 7 and data['trend'][-1]['count'] == 2
    assert data['attention_total'] == 1  # no_evidence 屬於需留意，不等於錯誤
    assert 0 < data['cited_ratio'] < 1
    assert {t['key'] for t in data['topics']} >= {'documents'}
    assert c.get('/api/admin/analytics?days=12', headers=h).status_code == 400
    csv_res = c.get('/api/admin/analytics/export?days=30', headers=h)
    assert csv_res.status_code == 200
    assert csv_res.content.startswith('﻿'.encode('utf-8'))
    assert '日期(UTC)' in csv_res.text


def test_public_event_whitelist_and_rate_limit(env):
    c, _, ua = env
    assert c.post('/api/usage/event', json={'event': 'voice_input', 'role': 'student'}).json()['recorded']
    assert c.post('/api/usage/event', json={'event': 'chat'}).status_code == 400  # chat 只由伺服器記錄
    assert c.post('/api/usage/event', json={'event': 'drop_table'}).status_code == 400
    for _ in range(70):
        last = c.post('/api/usage/event', json={'event': 'read_aloud'})
    assert last.status_code == 429


def test_stats_can_be_disabled(env, monkeypatch):
    c, db, ua = env
    monkeypatch.setenv('UNIBEAN_USAGE_STATS', '0')
    c.post('/api/chat', json={'question': '你好'})
    assert c.post('/api/usage/event', json={'event': 'map_route'}).json()['recorded'] is False
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE IF NOT EXISTS usage_daily(day TEXT)')
        assert con.execute('SELECT COUNT(*) FROM usage_daily').fetchone()[0] == 0
