"""同步大同大學學年度行事曆：官方公告頁 → PDF 附件 → 結構化 JSON（04_爬蟲與同步/08_學年度行事曆_結構化.json）。

用法（專案根目錄）：
  .\\.venv\\Scripts\\python.exe '.\\11_執行與維護工具\\同步行事曆.py'                 # 從官網下載
  .\\.venv\\Scripts\\python.exe '.\\11_執行與維護工具\\同步行事曆.py' --pdf <PDF路徑>   # 改用本機 PDF（離線）
只存取官方白名單網域；每筆日程都核對星期，解析數量不足或有無法核對的行時不覆蓋既有資料。
寫入後需重新啟動 FastAPI 才會載入新資料。
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from importlib import import_module

PDF_DIR = ROOT / '04_爬蟲與同步' / '行事曆附件'


def download_pdf(m, url: str) -> bytes:
    import httpx
    if not m.is_official(url):
        raise ValueError('不是官方白名單網址')
    with httpx.Client(timeout=httpx.Timeout(25, connect=6), follow_redirects=False,
                      headers={'User-Agent': m.USER_AGENT}, trust_env=True) as client:
        for _ in range(3):
            r = client.get(url)
            if r.status_code in (301, 302, 303, 307, 308):
                url = m.safe_link(r.headers.get('location', ''), url) or ''
                if not url:
                    raise ValueError('重新導向到非官方網址')
                continue
            r.raise_for_status()
            if len(r.content) > 8_000_000 or not r.content.startswith(b'%PDF-'):
                raise ValueError('不是 PDF 或檔案過大')
            return r.content
    raise ValueError('重新導向次數過多')


def main():
    ap = argparse.ArgumentParser(description='同步大同大學學年度行事曆')
    ap.add_argument('--pdf', help='改用本機 PDF（例如校方提供的檔案）')
    ap.add_argument('--year', type=int, default=115, help='學年度（預設 115）')
    args = ap.parse_args()
    m = import_module('02_後端服務.main')
    cal = import_module('02_後端服務.academic_calendar')
    from pypdf import PdfReader

    page = cal.OFFICIAL_PAGE
    if args.pdf:
        raw = Path(args.pdf).read_bytes()
        pdf_url, pdf_name, origin = None, Path(args.pdf).name, '本機 PDF'
    else:
        html = m.fetch_html(page)
        atts = [a for a in m.pdf_attachments(html, page, limit=5) if '行事曆' in a[1]]
        if not atts:
            raise SystemExit('官方頁面找不到行事曆 PDF 附件，既有資料保留。')
        pdf_url, pdf_name = atts[0]
        raw = download_pdf(m, pdf_url)
        origin = '官方網站'
    text = '\n'.join((p.extract_text() or '') for p in PdfReader(io.BytesIO(raw)).pages)
    events, rejected = cal.parse_calendar_text(text, args.year)
    print(f'來源：{origin}｜{pdf_name}')
    print(f'解析日程 {len(events)} 筆；星期無法核對 {len(rejected)} 行')
    for line in rejected:
        print('  ! 未收錄：', line)
    if len(events) < 40 or rejected:
        raise SystemExit('解析結果不完整，未覆蓋既有資料；請人工檢查 PDF 版面。')
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    saved = PDF_DIR / f'{args.year}學年度行事曆.pdf'
    saved.write_bytes(raw)
    version = ''
    import re
    hit = re.search(r'\(定稿\)\s*(\d+\.\d+\.\d+)', pdf_name)
    if hit:
        version = hit.group(1)
    data = {
        'academic_year': args.year,
        'source': {'title': f'大同大學{args.year}學年度行事曆' + (f'（定稿 {version}）' if version else ''),
                   'page': page, 'pdf_url': pdf_url, 'pdf_name': pdf_name, 'origin': origin,
                   'version_date': version or None, 'sha256': hashlib.sha256(raw).hexdigest(),
                   'note': '註冊課務組公告；行事曆各項活動時間若有變動，將公告於學校網站。'},
        'fetched_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'verification': '每筆日程的星期皆與日期推算一致（程式自動核對），非校方另行核定。',
        'events': events,
    }
    cal.DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'已寫入：{cal.DATA_FILE}')
    print(f'PDF 副本：{saved}')
    print('請重新啟動 FastAPI 以載入新行事曆。')


if __name__ == '__main__':
    main()
