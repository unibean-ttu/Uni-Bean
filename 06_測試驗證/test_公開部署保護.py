"""2026-12-10 公開部署（GitHub Pages＋Tailscale Funnel）保護：
從 Funnel 進來的請求不能使用管理端與開發者端；公開問答 API 仍可用；CORS 允許 GitHub Pages 前端。不連外網。"""
import importlib

from fastapi.testclient import TestClient

m = importlib.import_module('02_後端服務.main')
client = TestClient(m.app)
FUNNEL = {'Tailscale-Funnel-Request': '?1'}
PAGES = 'https://unibean-ttu.github.io'


def test_private_paths_blocked_through_funnel():
    for path in ('/admin', '/admin-assets/admin.js', '/api/admin/status', '/api/admin/overview',
                 '/developer', '/api/dev/diagnostics'):
        r = client.get(path, headers=FUNNEL)
        assert r.status_code == 404, path
        assert '本機' in r.json()['detail']
    r = client.post('/api/admin/login', headers=FUNNEL, json={'username': 'x', 'password': 'y' * 12})
    assert r.status_code == 404


def test_local_admin_still_works():
    assert client.get('/admin').status_code == 200
    assert client.get('/api/admin/status').status_code == 200


def test_public_api_still_works_through_funnel():
    assert client.get('/api/health', headers=FUNNEL).status_code == 200
    r = client.post('/api/chat', headers=FUNNEL, json={'question': '事資系官網在哪裡？', 'role': 'student', 'context': []})
    assert r.status_code == 200 and r.json().get('answer')
    # 前台頁面本身仍可開
    assert client.get('/', headers=FUNNEL).status_code == 200


def test_cors_allows_github_pages_only_for_public_api():
    r = client.options('/api/chat', headers={'Origin': PAGES, 'Access-Control-Request-Method': 'POST',
                                             'Access-Control-Request-Headers': 'content-type'})
    assert r.headers.get('access-control-allow-origin') == PAGES
    r = client.get('/api/health', headers={'Origin': 'https://evil.example.com'})
    assert 'access-control-allow-origin' not in r.headers
