"""本機排程用：手動執行或設成 Windows 工作排程器；預設每 180 分鐘同步一次。
只存取設定來源白名單；無法存取校方私人 API，也不會突破登入權限。

每次同步會優先補抓「尚無正文」的公告內文（預設 28 篇，--detail-limit 可調，最多 120）。
多同步幾次即可逐步補齊，不必一次對校方主機發出大量請求。

另外同步「校務法規系統」（tturule.ttu.edu.tw）：每次最多讀取 --rule-limit 篇法規全文（預設 40，0 表示不同步法規，
最多 400），優先抓尚未收錄的法規，其餘輪流重新檢查；每次請求間隔 1 秒。
只同步法規：--rules-only。
"""
from __future__ import annotations
import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from importlib import import_module


def main():
    parser=argparse.ArgumentParser(description='Uni-Bean v1.0 官方公開資料同步')
    parser.add_argument('--once',action='store_true',help='只同步一次')
    parser.add_argument('--interval-minutes',type=int,default=180,help='每次同步間隔（最小 60 分鐘）')
    parser.add_argument('--site',default=None,help='只同步指定來源代碼（可選）')
    parser.add_argument('--items-per-page',type=int,default=12,choices=range(12,61),metavar='12-60',help='每個列表頁最多收錄幾篇（預設 12）')
    parser.add_argument('--detail-limit',type=int,default=None,help='每次最多補抓幾篇內文（1–120，預設 28）')
    parser.add_argument('--pdf-limit',type=int,default=None,help='每次最多讀取幾份 PDF 附件（0–30，預設 8；0 表示不讀 PDF）')
    parser.add_argument('--rounds',type=int,default=1,help='搭配 --once：連續同步幾輪以補齊內文（1–10，每輪間隔 20 秒）')
    parser.add_argument('--rule-limit',type=int,default=40,help='每次最多讀取幾篇校務法規全文（0–400，預設 40；0 表示不同步法規）')
    parser.add_argument('--rules-only',action='store_true',help='只同步校務法規系統，不同步公告')
    args=parser.parse_args()
    if not 0 <= args.rule_limit <= 400:
        parser.error('--rule-limit 需介於 0 到 400。')
    if not args.once and args.interval_minutes<60:
        parser.error('同步間隔需至少60分鐘，避免對校方網站造成負擔。')
    if args.detail_limit is not None:
        if not 1 <= args.detail_limit <= 120:
            parser.error('--detail-limit 需介於 1 到 120。')
        os.environ['UNIBEAN_DETAIL_LIMIT']=str(args.detail_limit)
    if args.pdf_limit is not None:
        if not 0 <= args.pdf_limit <= 30:
            parser.error('--pdf-limit 需介於 0 到 30。')
        os.environ['UNIBEAN_PDF_LIMIT']=str(args.pdf_limit)
    if not 1 <= args.rounds <= 10:
        parser.error('--rounds 需介於 1 到 10。')
    # 環境變數需在載入主程式前設定
    os.environ['UNIBEAN_ITEMS_PER_PAGE']=str(args.items_per_page)
    m=import_module('02_後端服務.main')
    print(f'資料庫：{m.DB_FILE}',flush=True)
    rs=import_module('02_後端服務.rule_sync')

    def sync_rules():
        if args.rule_limit<=0 or args.site:
            return
        print(f'[{datetime.now():%Y-%m-%d %H:%M:%S}] 開始同步校務法規系統（本次最多 {args.rule_limit} 篇）...',flush=True)
        try:
            r=rs.sync_rules(m.store,page_limit=args.rule_limit)
            print(f"法規：清單 {r.get('listed')} 篇（新列入 {r.get('new_listed')}）；本次讀取 {r.get('fetched')} 篇、"
                  f"更新 {r.get('saved_rules')} 篇（{r.get('chunks_saved')} 段）、未變更 {r.get('unchanged')}、無正文 {r.get('empty')}；"
                  f"官方已移除而停用 {r.get('disabled')} 段；尚未讀取 {r.get('not_yet_fetched')} 篇；法規文件共 {r.get('rule_documents')} 段；"
                  f"請求 {r.get('requests')} 次",flush=True)
            for e in r.get('errors',[])[:10]:print('  -',e,flush=True)
        except Exception as exc:
            print('法規同步失敗:',type(exc).__name__,str(exc)[:160],flush=True)

    while True:
        if args.rules_only:
            sync_rules()
            if args.once:break
            print(f'下次於 {args.interval_minutes} 分鐘後嘗試。停止請按 Ctrl+C。',flush=True)
            try:time.sleep(args.interval_minutes*60)
            except KeyboardInterrupt:break
            continue
        for n in range(args.rounds if args.once else 1):
            print(f'[{datetime.now():%Y-%m-%d %H:%M:%S}] 開始校網同步'+(f'（第 {n+1}/{args.rounds} 輪）' if args.rounds>1 else '')+'...',flush=True)
            try:
                result=m.refresh(force=True,site_code=args.site)
                d=result.get('detail') or {}
                print('狀態:',result.get('status'),'列表取得:',result.get('received'),
                      '錯誤數:',len(result.get('errors',[])),flush=True)
                if d:
                    print(f"內文補抓：嘗試 {d.get('attempted')} 篇、取得 {d.get('got_body')} 篇；"
                          f"內容變更 {d.get('changed')} 篇；純圖片暫停重試 {d.get('paused_no_text', 0)} 篇；資訊頁 {d.get('info_pages_ok', 0)}/{d.get('info_pages', 0)}；PDF 附件 {d.get('pdf_ok', 0)}/{d.get('pdf_tried', 0)}；資料庫含正文 {d.get('with_body')}/{d.get('total_notices')}",flush=True)
                for error in result.get('errors',[])[:10]:print('  -',error,flush=True)
                if d and d.get('attempted')==0 and n+1<args.rounds:
                    print('已無待補抓的公告，提前結束。',flush=True);break
            except Exception as exc:
                print('同步失敗:',type(exc).__name__,str(exc)[:160],flush=True)
            if n+1<args.rounds:time.sleep(20)
        sync_rules()
        if args.once:break
        print(f'下次於 {args.interval_minutes} 分鐘後嘗試。停止請按 Ctrl+C。',flush=True)
        try:time.sleep(args.interval_minutes*60)
        except KeyboardInterrupt:break

if __name__=='__main__':main()
