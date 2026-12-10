"""匯出 SQLite 公開校網資料至中文 JSON，保留審核狀態與日期，不匯出個資。"""
import json, sqlite3, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from importlib import import_module
classify=import_module('02_後端服務.intent_router').topic_of_document
DB=ROOT/'03_校務資料庫'/'校網資料.sqlite3'
OUT=ROOT/'03_校務資料庫'/'JSON匯出'
OUT.mkdir(parents=True,exist_ok=True)
with sqlite3.connect(DB) as conn:
    conn.row_factory=sqlite3.Row
    rows=[dict(row) for row in conn.execute("""SELECT n.id,n.title,n.url,n.source,n.source_code,n.label,n.date,n.summary,n.text,n.fetched_at,
              COALESCE(r.status,'pending') AS review_status,r.reviewed_at
              FROM notices n LEFT JOIN document_reviews r ON r.document_id=n.id""")]
for v in rows:
    v['topic']=classify(v.get('title') or '',v.get('source_code') or '')
    v['is_school_verified']=False
    v['note']='公開網站取得或歷史摘要；不等於校方認證。'
    v['text_status']='body' if len(v.get('text') or '')>=90 else 'title_or_summary_only'
target=OUT/'校務公開文件_含主題與審核狀態.json'
target.write_text(json.dumps({'schema_version':'1.0','items':rows},ensure_ascii=False,indent=2),encoding='utf-8-sig')
print('JSON 匯出完成:',target,'文件數:',len(rows))
