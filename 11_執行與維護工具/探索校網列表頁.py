"""從各單位首頁的選單，找出與學生事務有關的「列表頁」（RPage /p/412-…），寫入
04_爬蟲與同步/09_自動探索列表頁.json，供同步時一併抓取其中的公告與說明文章。

- 只讀各單位首頁（每站 1 次請求，間隔 1 秒），不深入爬取。
- 只收與首頁同一主機、且在官方白名單內的網址；依選單文字的關鍵字篩選，每站最多 8 頁。
- 產生的 JSON 可人工刪改；同步程式只讀取 enabled 為 true 的項目。

用法（專案根目錄）：
  .\\.venv\\Scripts\\python.exe '.\\11_執行與維護工具\\探索校網列表頁.py'
"""
from __future__ import annotations

import json
import argparse
import re
import sys
import time
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from importlib import import_module  # noqa: E402

KEEP = re.compile(r'最新消息|公告|消息|修業|規定|辦法|規章|法規|課程|選課|學程|獎助|獎學金|助學|工讀|申請|須知|流程|表單|下載|業務|服務|'
                  r'常見問題|FAQ|招生|入學|註冊|學籍|休學|復學|證明|畢業|宿舍|住宿|交換|雙聯|學分|抵免|實習|就業|輔導|諮商|保險|兵役|'
                  r'學雜費|繳費|減免|貸款|校園|生活|健康|安全|借閱|開館', re.I)
SKIP = re.compile(r'成員|師資|教師|兼任|榮譽|傑出|系友|位置|聯繫|聯絡|簡介|沿革|歷史|環境|設備|English|相簿|影音|活動花絮|成果|榮譽榜|'
                  r'研究|實驗室|計畫|產學|會議紀錄|網站地圖|Sitemap', re.I)
PER_SITE = 8


def main():
    parser = argparse.ArgumentParser(description='探索官方網站的學生服務列表頁')
    parser.add_argument('--per-site', type=int, default=PER_SITE, choices=range(1, 25), metavar='1-24')
    args = parser.parse_args()
    m = import_module('02_後端服務.main')
    from bs4 import BeautifulSoup
    out, total = [], 0
    path = ROOT / '04_爬蟲與同步' / '09_自動探索列表頁.json'
    # 保留先前人工停用（enabled=false）的頁面設定。
    try:
        old = json.loads(path.read_text(encoding='utf-8-sig')).get('list_pages', [])
        disabled = {r['url'] for r in old if not r.get('enabled', True)}
    except (OSError, ValueError):
        old = []
        disabled = set()
    for site in m.SOURCES:
        time.sleep(1.0)
        try:
            html = m.fetch_html(site.url)
        except Exception as exc:
            print(f'{site.code} {site.name}：首頁讀取失敗（{type(exc).__name__}）', flush=True)
            continue
        soup = BeautifulSoup(html, 'html.parser')
        host = urlparse(site.url).hostname
        picked, seen = [], set()
        for a in soup.select('a[href]'):
            name = re.sub(r'\s+', ' ', a.get_text(' ', strip=True))
            if not name or len(name) > 20 or not KEEP.search(name) or SKIP.search(name):
                continue
            url = m.safe_link(a['href'], site.url)
            if not url or urlparse(url).hostname != host or '/p/412-' not in url:
                continue
            key = re.sub(r'\?.*$', '', url)
            if key in seen:
                continue
            seen.add(key)
            picked.append({'code': site.code, 'site': site.name, 'name': name, 'url': url,
                           'enabled': url not in disabled})
            if len(picked) >= args.per_site:
                break
        total += len(picked)
        print(f'{site.code} {site.name}：{len(picked)} 頁 ' + '、'.join(p['name'] for p in picked), flush=True)
        out.extend(picked)
    # 首頁選單調整或暫時連線失敗時，保留先前已設定的來源。
    known_urls = {row['url'] for row in out}
    for row in old:
        if row['url'] not in known_urls:
            out.append(row)
            known_urls.add(row['url'])
    total = len(out)
    path.write_text(json.dumps({
        '說明': '由「11_執行與維護工具/探索校網列表頁.py」從各單位首頁選單自動找出的列表頁；只含同主機官方網址。'
                '可把 enabled 改為 false 停用某頁，或直接刪除。同步時會抓取這些頁面列出的公告與說明文章。',
        'generated_at': date.today().isoformat(),
        'list_pages': out}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'共 {total} 頁，已寫入 {path}', flush=True)


if __name__ == '__main__':
    main()
