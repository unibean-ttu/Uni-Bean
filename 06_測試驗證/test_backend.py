from pathlib import Path
from fastapi.testclient import TestClient

from importlib import import_module
m = import_module("02_後端服務.main")

HTML = '''<html><body><header><a href="/p/406-100-999.php">導航項目</a></header>
<section class="mlist"><ul>
<li><span>2026-11-23</span><a href="/p/406-1002-999.php">115學年度學生獎助學金申請公告</a></li>
<li><span>2026-11-21</span><a href="/p/406-1002-998.php">115學年度選課與加退選重要時程公告</a></li>
<li><a href="https://evil.example/post">校外不受信任網站的公告連結</a></li>
</ul></section></body></html>'''


def test_site_restrictions():
    assert m.is_official("https://dean.ttu.edu.tw/")
    assert not m.is_official("http://dean.ttu.edu.tw/")
    assert not m.is_official("https://dean.ttu.edu.tw.evil.example/")
    assert not m.is_official("https://dean.ttu.edu.tw:444/")
    assert m.safe_link("/p/406-123.php", "https://dean.ttu.edu.tw/") == "https://dean.ttu.edu.tw/p/406-123.php"
    assert not m.safe_link("https://evil.example/a", "https://dean.ttu.edu.tw/")


def test_extract_real_only():
    items = m.extract_items(HTML, m.SOURCES[1])
    assert len(items) == 2
    assert items[0]["date"] == "2026-11-23"
    assert "獎助學金" in items[0]["title"]
    assert all(m.is_official(row["url"]) for row in items)


def test_store_cjk_search(tmp_path):
    store = m.Store(tmp_path / "test.sqlite3")
    items = m.extract_items(HTML, m.SOURCES[1])
    store.save_batch(items)
    assert store.count() == 2
    assert store.search("獎助學金")
    assert store.search("加退選")
    assert not store.search("籃球全國賽事")
    assert store.latest(1)[0]["date"] == "2026-11-23"


def test_api_health_and_chat_with_fixture(monkeypatch, tmp_path):
    store = m.Store(tmp_path / "test_api.sqlite3")
    store.save_batch(m.extract_items(HTML, m.SOURCES[1]))
    monkeypatch.setattr(m, 'store', store)
    client = TestClient(m.app)
    health = client.get("/api/health").json()
    assert health["documents"] == 2
    assert client.get("/api/official/offices").status_code == 200
    assert client.get("/api/official/search?q=%E7%8D%8E%E5%8A%A9%E5%AD%B8%E9%87%91").json()["items"]
    r = client.post("/api/chat", json={"question": "請問獎助學金怎麼申請？", "role":"student"})
    assert r.status_code == 200
    body = r.json()
    assert body["sources"]
    assert body["status"] == "official_retrieval"
    assert body["sources"][0]["url"].startswith(m.SOURCES[1].url.rstrip('/'))
    r2 = client.post("/api/chat", json={"question": "籃球全國賽事結果是什麼？"})
    assert r2.status_code == 200
    assert r2.json()["status"] == "no_evidence"
    assert client.get("/").status_code == 200
    assert "Uni-Bean" in client.get("/").text


def test_full_refresh_pipeline_without_external_network(monkeypatch, tmp_path):
    """Tests fetching/parsing/indexing through the public API using local HTML fixtures."""
    local_store = m.Store(tmp_path / "fresh.sqlite3")
    monkeypatch.setattr(m, 'store', local_store)
    monkeypatch.setattr(m, '_last_attempt', 0.0)
    monkeypatch.setattr(m, 'fetch_html', lambda url: HTML)
    result = m.refresh(force=True)
    assert result['status'] == 'updated'
    assert local_store.count() == len(m.SOURCES) * 2
    assert TestClient(m.app).get('/api/official/announcements?limit=5').json()['items']


def test_force_refresh_does_not_return_cached(monkeypatch, tmp_path):
    local_store = m.Store(tmp_path / "forced.sqlite3")
    monkeypatch.setattr(m, 'store', local_store)
    monkeypatch.setattr(m, '_last_attempt', m.time.monotonic())
    monkeypatch.setattr(m, '_last_success', m.time.time())
    monkeypatch.setattr(m, 'fetch_html', lambda url: HTML)
    result = m.refresh(force=True)
    assert result['status'] == 'updated'
    assert result['received'] == 2 * len(m.SOURCES)
    assert len(result['sites']) == len(m.SOURCES)
    assert all(v['status'] == 'ok' for v in result['sites'])


def test_new_article_type_405_is_accepted():
    html = '<html><body><main><a href="/p/405-1077-41768,c3401.php">115-1事業與資訊經營學系獎學金公告</a></main></body></html>'
    items = m.extract_items(html, m.SOURCES[4])
    assert len(items) == 1
    assert '/p/405-' in items[0]['url']


def test_utf8_json_response_header():
    response = TestClient(m.app).get('/api/health')
    assert 'charset=utf-8' in response.headers['content-type']


def test_empty_refresh_returns_site_diagnostics(monkeypatch, tmp_path):
    local_store = m.Store(tmp_path / "empty.sqlite3")
    monkeypatch.setattr(m, 'store', local_store)
    monkeypatch.setattr(m, 'fetch_html', lambda url: '<html><body>沒有符合條件的公告</body></html>')
    result = m.refresh(force=True)
    assert result['status'] == 'unavailable'
    assert result['received'] == 0
    assert len(result['sites']) == len(m.SOURCES)
    # 已知無法自動擷取的網站（07_公告列表頁與資訊頁.json）標示 unsupported 並附原因，其餘為 no_items。
    unsupported = m.CRAWL_EXTRA['unsupported']
    for s in result['sites']:
        assert s['status'] == ('unsupported' if s['code'] in unsupported else 'no_items')
        if s['status'] == 'unsupported':
            assert s['reason'] == unsupported[s['code']]


def test_http_links_on_allowlisted_hosts_upgrade_to_https():
    # 校網公告常寫成 http://，只有白名單主機會升級為 https；其他網域仍拒絕。
    assert m.safe_link("http://reg.ttu.edu.tw/p/406-1032-1,r163.php", "https://reg.ttu.edu.tw/") == "https://reg.ttu.edu.tw/p/406-1032-1,r163.php"
    assert not m.safe_link("http://evil.example/p/406-1.php", "https://reg.ttu.edu.tw/")
    assert not m.safe_link("http://reg.ttu.edu.tw:8080/p/406-1.php", "https://reg.ttu.edu.tw/")
    html = '<ul class="mlist"><li><span class="mtitle"><a href="http://reg.ttu.edu.tw/p/406-1032-77,r163.php">115學年度第1學期辦理畢業離校注意事項</a></span> 2026-11-17</li></ul>'
    src = next(s for s in m.SOURCES if s.url.startswith('https://reg.'))
    items = m.extract_items(html, src)
    assert len(items) == 1 and items[0]['url'].startswith('https://reg.ttu.edu.tw/')
