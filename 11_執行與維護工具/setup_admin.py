# -*- coding: utf-8 -*-
"""Set admin credentials locally, without including a default password."""
import sys, getpass, importlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
admin = importlib.import_module('02_後端服務.admin')
print('Uni-Bean 1.0 管理員帳號設定')
print('密碼長度至少 12 字元。')
username = input('管理員帳號 [admin]: ').strip() or 'admin'
password = getpass.getpass('新密碼：')
confirm = getpass.getpass('再次輸入：')
if password != confirm:
    raise SystemExit('兩次輸入不同，未設定。')
admin.configure_admin(password, username)
print('設定成功。可開啟 http://127.0.0.1:8000/admin')
