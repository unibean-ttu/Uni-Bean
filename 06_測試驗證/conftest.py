"""測試隔離：所有測試改用正式資料庫的「暫存複本」，不寫入 03_校務資料庫。

必須在任何 02_後端服務 模組被 import 之前設定 UNIBEAN_DB，
因此放在 conftest.py 最上層執行。匿名統計、回饋及 JSON 匯出都會寫到暫存資料夾。
"""
import os
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_PROD_DB = ROOT / '03_校務資料庫' / '校網資料.sqlite3'
_TMP = Path(tempfile.mkdtemp(prefix='unibean_test_'))
_TEST_DB = _TMP / '校網資料_測試複本.sqlite3'
if _PROD_DB.is_file():
    # 使用 SQLite backup API，避免複製到寫入中的檔案。
    with sqlite3.connect(_PROD_DB) as src, sqlite3.connect(_TEST_DB) as dst:
        src.backup(dst)
os.environ['UNIBEAN_DB'] = str(_TEST_DB)
os.environ.setdefault('UNIBEAN_USE_OLLAMA', '0')


def pytest_sessionfinish(session, exitstatus):
    shutil.rmtree(_TMP, ignore_errors=True)
