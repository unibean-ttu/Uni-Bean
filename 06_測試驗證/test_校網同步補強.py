"""校網同步補強：優先補抓無正文公告、純圖片暫停重試、內容變更重設審查、列表頁與資訊頁。全程不連外網。"""
import importlib

import pytest

m = importlib.import_module('02_後端服務.main')

BODY = '大同大學公告內容。' * 15  # > 90 字


def item(i, site, text=''):
    return {'id': f'id{site}{i}', 'title': f'{site} 第 {i} 則公告標題文字', 'url': f'https://reg.ttu.edu.tw/p/406-1032-{site}{i},r1.php',
            'source': site, 'source_code': site, 'label': 'academic', 'date': None, 'summary': '', 'text': text}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    st = m.Store(tmp_path / 'sync.sqlite3')
    monkeypatch.setattr(m, 'store', st)
    sites = [m.Source(f'S{n}', f'網站{n}', 'academic', f'https://reg.ttu.edu.tw/s{n}', 'academic') for n in range(40)]
    monkeypatch.setattr(m, 'SOURCES', sites)
    monkeypatch.setattr(m, 'CRAWL_EXTRA', {'list_pages': {}, 'info_pages': [], 'unsupported': {}})
    listings = {s.code: [item(i, s.code) for i in range(3)] for s in sites}
    monkeypatch.setattr(m, 'extract_items', lambda html, site: [dict(x) for x in listings[site.code]])
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return url
    monkeypatch.setattr(m, 'fetch_html', fake_fetch)
    return st, sites, fetched, monkeypatch


def test_every_site_gets_detail_and_body_first(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'extract_article', lambda html: BODY)
    r1 = m.refresh(force=True)
    assert r1['detail']['attempted'] == 28 and r1['detail']['with_body'] == 28
    r2 = m.refresh(force=True)
    # 第二輪不重抓已有正文的公告，40 個網站都輪得到。
    assert r2['detail']['with_body'] == 56
    with st.connect() as con:
        sites_with_body = {r[0] for r in con.execute("SELECT DISTINCT source_code FROM notices WHERE length(text)>=90")}
    assert len(sites_with_body) == 40


def test_image_only_pages_pause_after_three_tries(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    mp.setattr(m, 'extract_article', lambda html: '')
    for _ in range(3):
        m.refresh(force=True)
    r = m.refresh(force=True)
    assert r['detail']['attempted'] == 0 and r['detail']['paused_no_text'] == 3


def test_changed_content_resets_manual_review(env):
    st, *_ = env
    st.save_batch([item(1, 'S0', BODY)])
    with st.connect() as con:
        con.execute("INSERT INTO document_reviews(document_id,status,note,reviewed_at,reviewed_by) VALUES('idS01','reviewed','ok','2026-12-08','admin')")
    assert st.save_batch([item(1, 'S0', BODY)])['changed'] == 0  # 內容未變：保留
    assert st.save_batch([item(1, 'S0', BODY + '更新')])['changed'] == 1
    with st.connect() as con:
        row = con.execute("SELECT status,note FROM document_reviews WHERE document_id='idS01'").fetchone()
    assert row['status'] == 'pending' and '需重新審查' in row['note']


def test_title_only_refresh_keeps_body_and_review(env):
    st, *_ = env
    st.save_batch([item(1, 'S0', BODY)])
    assert st.save_batch([item(1, 'S0', '')])['changed'] == 0
    assert st.body_coverage()['with_body'] == 1


def test_list_pages_and_info_pages(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    extra_url = 'https://reg.ttu.edu.tw/p/412-1032-9.php'
    mp.setattr(m, 'CRAWL_EXTRA', {'list_pages': {'S0': [extra_url]},
                                  'info_pages': [{'code': 'S0', 'title': '借閱規則', 'url': 'https://reg.ttu.edu.tw/p/412-1032-8.php'}],
                                  'unsupported': {}})
    home = [item(0, 'S0')]
    more = [item(5, 'S0')]
    mp.setattr(m, 'extract_items', lambda html, site: [dict(x) for x in (more if html == extra_url else home)])
    mp.setattr(m, 'extract_article', lambda html: BODY)
    r = m.refresh(force=True)
    assert r['received'] == 2 and extra_url in fetched
    assert r['detail']['info_pages_ok'] == 1
    with st.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM notices WHERE title='借閱規則' AND length(text)>=90").fetchone()[0] == 1


def test_unsupported_site_is_labelled_not_error(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    mp.setattr(m, 'CRAWL_EXTRA', {'list_pages': {}, 'info_pages': [], 'unsupported': {'S0': '使用 ASP.NET 回傳'}})
    mp.setattr(m, 'extract_items', lambda html, site: [])
    r = m.refresh(force=True)
    assert r['sites'][0]['status'] == 'unsupported' and r['errors'] == []


def test_detail_limit_env(env, monkeypatch):
    st, sites, fetched, mp = env
    mp.setattr(m, 'extract_article', lambda html: BODY)
    monkeypatch.setenv('UNIBEAN_DETAIL_LIMIT', '500')
    assert m.refresh(force=True)['detail']['limit'] == 120


ARTICLE_WITH_PDF = ('<html><body><div class="mcont"><p>詳見附件</p>'
                    '<a href="/app/index.php?Action=downloadfile&file=AAA&fname=BBB">115學年度系際盃賽程表.pdf</a>'
                    '<a href="https://evil.example/x.pdf">外站.pdf</a></div></body></html>')


def test_pdf_attachment_link_detection():
    found = m.pdf_attachments(ARTICLE_WITH_PDF, 'https://sa.ttu.edu.tw/p/406-1008-1,r1.php')
    assert len(found) == 1
    url, name = found[0]
    assert url.startswith('https://sa.ttu.edu.tw/app/index.php?Action=downloadfile') and name.endswith('.pdf')
    # 只有外站 PDF：不接受；圖片連結也不當附件。
    assert m.pdf_attachments('<div class="mcont"><a href="https://evil.example/x.pdf">外站.pdf</a>'
                             '<a href="/var/file/1/img/1.png">賀！本系通過認證</a></div>', 'https://sa.ttu.edu.tw/') == []


def test_scanned_first_pdf_falls_back_to_second(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    html = ('<div class="mcont"><a href="/app/index.php?Action=downloadfile&file=1">教育部 函.PDF</a>'
            '<a href="/app/index.php?Action=downloadfile&file=2">甄選簡章.pdf</a></div>')
    mp.setattr(m, 'fetch_html', lambda url: html)
    mp.setattr(m, 'extract_article', lambda html: '')
    mp.setattr(m, 'fetch_pdf_text', lambda url: '. . . . 裝 . . . 訂' * 10 if url.endswith('file=1') else '甄選簡章報名資格與繳交文件說明。' * 4)
    mp.setenv('UNIBEAN_PDF_LIMIT', '30')
    r = m.refresh(force=True)
    assert r['detail']['pdf_tried'] == 6 and r['detail']['pdf_ok'] == 3
    with st.connect() as con:
        assert con.execute("SELECT COUNT(*) FROM notices WHERE text LIKE '%甄選簡章.pdf%' AND text NOT LIKE '%函.PDF%'").fetchone()[0] == 3


def test_pdf_text_used_when_page_has_no_body(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    mp.setattr(m, 'fetch_html', lambda url: ARTICLE_WITH_PDF)
    mp.setattr(m, 'extract_article', lambda html: '詳見附件')
    pdf_calls = []
    mp.setattr(m, 'fetch_pdf_text', lambda url: pdf_calls.append(url) or '匹克球團體賽賽程：第一場 12 月 10 日。' * 5)
    mp.setenv('UNIBEAN_PDF_LIMIT', '2')
    r = m.refresh(force=True)
    # 3 篇無正文公告，但 PDF 上限 2 份。
    assert r['detail']['pdf_tried'] == 2 and r['detail']['pdf_ok'] == 2 and len(pdf_calls) == 2
    with st.connect() as con:
        texts = [t for (t,) in con.execute("SELECT text FROM notices WHERE text LIKE '%【附件 PDF：%'")]
    assert len(texts) == 2 and '系際盃賽程表.pdf' in texts[0]


def test_scanned_pdf_is_not_used(env):
    st, sites, fetched, mp = env
    mp.setattr(m, 'SOURCES', sites[:1])
    mp.setattr(m, 'fetch_html', lambda url: ARTICLE_WITH_PDF)
    mp.setattr(m, 'extract_article', lambda html: '')
    mp.setattr(m, 'fetch_pdf_text', lambda url: '')  # 掃描檔：無文字
    r = m.refresh(force=True)
    assert r['detail']['pdf_ok'] == 0 and r['detail']['got_body'] == 0


def test_fetch_pdf_rejects_non_official():
    with pytest.raises(ValueError):
        m.fetch_pdf_text('https://evil.example/a.pdf')


def test_config_file_urls_are_official():
    for urls in m.CRAWL_EXTRA['list_pages'].values():
        assert all(m.is_official(u) for u in urls)
    assert all(m.is_official(r['url']) for r in m.CRAWL_EXTRA['info_pages'])
