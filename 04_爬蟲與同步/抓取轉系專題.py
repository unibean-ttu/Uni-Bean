# -*- coding: utf-8 -*-
"""取得大同大學註冊課務組的轉系專題與官方 PDF，並建立 SQLite 索引。"""
from pathlib import Path
import sys, importlib, json
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
m=importlib.import_module('02_後端服務.main')
from importlib import import_module
transfer=import_module('02_後端服務.transfer_demo')
print(json.dumps(transfer.sync_transfer(m.store),ensure_ascii=False,indent=2))
