"""開發者診斷（需登入、唯讀）與 PWA 檔案可正常提供。"""
import importlib
import json

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def env(tmp_path, monkeypatch):
    core = importlib.import_module('02_後端服務.main')
    admin = importlib.import_module('02_後端服務.admin')
    db = tmp_path / 'dev.sqlite3'
    monkeypatch.setattr(admin, 'DB_FILE', db)
    admin.initialize()
    monkeypatch.setattr(core, 'store', core.Store(db))
    admin.configure_admin('aVeryStrongPassword2026')
    with TestClient(core.app) as client:
        yield client


def test_diagnostics_requires_login_and_reports(env):
    c = env
    assert c.get('/api/dev/diagnostics').status_code == 401
    assert c.post('/api/admin/login', json={'username': 'admin', 'password': 'aVeryStrongPassword2026'}).status_code == 200
    d = c.get('/api/dev/diagnostics').json()
    assert d['app']['version'] == '1.0'
    assert d['database']['integrity'] == 'ok'
    assert d['database']['fts_consistent'] is True
    assert d['knowledge']['cards'] >= 13
    assert 'enabled' in d['ollama'] and 'reachable' in d['ollama']
    assert 'RBAC' in d['notice']


def test_developer_and_admin_pages_served(env):
    c = env
    page = c.get('/developer')
    assert page.status_code == 200 and '開發者診斷' in page.text
    assert c.get('/admin-assets/developer.js').status_code == 200
    assert '使用數據分析' in c.get('/admin').text


def test_pwa_files(env):
    c = env
    manifest = c.get('/manifest.webmanifest')
    assert manifest.status_code == 200
    data = json.loads(manifest.content)
    assert data['name'] == 'Uni-Bean 豆有所應' and data['display'] == 'standalone'
    for icon in data['icons']:
        assert c.get('/' + icon['src']).status_code == 200
    sw = c.get('/sw.js')
    assert sw.status_code == 200 and '/api/' in sw.text
    home = c.get('/').text
    assert 'manifest.webmanifest' in home and 'roleRecommendList' in home and 'chatMic' in home
    assert 'data-travel-mode="bicycling"' in home and 'roleFreeAsk' in home
