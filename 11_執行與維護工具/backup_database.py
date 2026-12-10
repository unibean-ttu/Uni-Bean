# -*- coding: utf-8 -*-
"""Back up the SQLite database using the online backup API."""
import os, sqlite3
from pathlib import Path
from datetime import datetime
ROOT = Path(__file__).resolve().parents[1]
source = Path(os.getenv('UNIBEAN_DB', str(ROOT/'03_校務資料庫'/'校網資料.sqlite3')))
folder = ROOT/'10_資料備份'
folder.mkdir(parents=True,exist_ok=True)
if not source.is_file():
    raise SystemExit('找不到資料庫：'+str(source))
target = folder/('校務資料庫備份_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.sqlite3')
with sqlite3.connect(source) as original, sqlite3.connect(target) as backup:
    original.backup(backup)
print('SQLite 備份成功：'+str(target))
