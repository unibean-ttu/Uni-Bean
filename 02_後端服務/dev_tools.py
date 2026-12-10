"""Uni-Bean v1.0 開發者端：唯讀系統診斷。

- 需要管理員登入（目前尚無獨立的開發者角色／RBAC，這點在頁面上會清楚標示）。
- 只讀取狀態，不執行同步、不修改資料、不在伺服器上執行測試。
- 測試結果來自維護腳本 11_執行與維護工具/run_tests.ps1 產生的 JUnit XML。
"""
from __future__ import annotations

import json
import os
import platform
import sqlite3
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends

from .admin import require_user

ROOT = Path(__file__).resolve().parent.parent
TEST_REPORT = ROOT / '06_測試驗證' / '最近測試結果.xml'
router = APIRouter()


def _iso(ts: float | None):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec='seconds') if ts else None


def _ollama():
    enabled = os.getenv('UNIBEAN_USE_OLLAMA', '0') == '1'
    model = os.getenv('UNIBEAN_OLLAMA_MODEL', 'qwen2.5:3b')
    info = {'enabled': enabled, 'model': model, 'endpoint': 'http://127.0.0.1:11434',
            'reachable': False, 'model_installed': None, 'error': None}
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            r = client.get('http://127.0.0.1:11434/api/tags')
            r.raise_for_status()
            names = [m.get('name', '') for m in r.json().get('models', [])]
            info['reachable'] = True
            info['model_installed'] = any(n == model or n.startswith(model + ':') for n in names)
            info['installed_models'] = names[:20]
    except (httpx.HTTPError, ValueError) as exc:
        info['error'] = type(exc).__name__
    return info


def _database(core):
    db = Path(core.store.db)
    out = {'file': db.name, 'size_bytes': db.stat().st_size if db.exists() else 0}
    con = sqlite3.connect(db, timeout=10)
    try:
        out['integrity'] = con.execute('PRAGMA quick_check').fetchone()[0]
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'notice_fts_%'")]
        out['tables'] = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables if t != 'sqlite_sequence'}
        notices = out['tables'].get('notices', 0)
        fts = out['tables'].get('notice_fts', 0)
        out['fts_consistent'] = notices == fts
        out['orphan_fts'] = con.execute('SELECT COUNT(*) FROM notice_fts WHERE id NOT IN (SELECT id FROM notices)').fetchone()[0]
        out['documents_with_body'] = con.execute("SELECT COUNT(*) FROM notices WHERE length(COALESCE(text,'')) >= 90").fetchone()[0]
        out['documents_title_only'] = notices - out['documents_with_body']
    finally:
        con.close()
    return out


def _json_export(core, notices: int):
    path = Path(core.store.db).parent / 'JSON匯出' / '校務公開文件_含主題與審核狀態.json'
    if not path.exists():
        return {'exists': False}
    try:
        data = json.loads(path.read_text(encoding='utf-8-sig'))
        count = len(data.get('items', []))
    except (ValueError, OSError):
        return {'exists': True, 'readable': False}
    return {'exists': True, 'readable': True, 'items': count, 'matches_sqlite': count == notices,
            'modified_at': _iso(path.stat().st_mtime)}


def _tests():
    if not TEST_REPORT.exists():
        return {'available': False, 'command': "powershell -NoProfile -ExecutionPolicy Bypass -File '.\\11_執行與維護工具\\run_tests.ps1'"}
    try:
        root = ET.parse(TEST_REPORT).getroot()
        suite = root if root.tag == 'testsuite' else root.find('testsuite')
        attrs = suite.attrib
        total = int(attrs.get('tests', 0))
        failed = int(attrs.get('failures', 0)) + int(attrs.get('errors', 0))
        skipped = int(attrs.get('skipped', 0))
        return {'available': True, 'total': total, 'failed': failed, 'skipped': skipped,
                'passed': total - failed - skipped, 'seconds': float(attrs.get('time', 0)),
                'ran_at': attrs.get('timestamp') or _iso(TEST_REPORT.stat().st_mtime)}
    except (ET.ParseError, OSError, ValueError, AttributeError):
        return {'available': False, 'error': '測試報告無法解析'}


@router.get('/api/dev/diagnostics')
def diagnostics(username: str = Depends(require_user)):
    from . import main as core
    from . import topic_knowledge, transfer_demo, usage_analytics
    database = _database(core)
    checks = core.store.get_source_checks()
    by_status: dict[str, int] = {}
    for row in checks.values():
        by_status[row['status']] = by_status.get(row['status'], 0) + 1
    cards = topic_knowledge.records()
    topics: dict[str, int] = {}
    for c in cards:
        topics[c['topic']] = topics.get(c['topic'], 0) + 1
    return {
        'app': {'name': 'Uni-Bean 豆有所應', 'version': '1.0', 'python': sys.version.split()[0],
                'platform': platform.platform(terse=True), 'checked_at': _iso(datetime.now(timezone.utc).timestamp())},
        'ollama': _ollama(),
        'database': database,
        'json_export': _json_export(core, database['tables'].get('notices', 0)),
        'sync': {'configured_sites': len(core.SOURCES), 'checked_sites': len(checks), 'by_status': by_status,
                 'last_success': _iso(core._last_success) if core._last_success else None,
                 'crawling': core._refresh_lock.locked(),
                 'transfer_live_sync': (transfer_demo.last_sync() or {}).get('checked_at')},
        'knowledge': {'cards': len(cards), 'by_topic': topics,
                      'transfer_rules_year': transfer_demo.criteria_registry().get('academic_year')},
        'usage_stats': {'enabled': usage_analytics.enabled(), 'retention_days': usage_analytics.RETENTION_DAYS},
        'tests': _tests(),
        'notice': '開發者診斷為唯讀資訊；目前沿用管理員登入，尚未建立獨立的開發者角色（RBAC 未完成）。',
    }
