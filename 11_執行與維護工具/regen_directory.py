from pathlib import Path
import json, sys
from importlib import import_module
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
ALIASES=import_module('02_後端服務.directory_lookup').ALIASES  # 常見簡稱（例如「事資」），供離線搜尋
p=root/'04_爬蟲與同步'
files=['01_行政處室網站清單.json','02_學術單位網站清單.json','03_學生服務網站清單.json']
items=[]
for filename in files:
 for item in json.loads((p/filename).read_text(encoding='utf-8-sig')):
  items.append(dict(code=item['code'],name=item['name'],type=item['type'],
    desc=item['description'],url=item['url'],q=item['name']+'相關服務與辦理方式？',
    validation=item['validation'],legacy=item.get('legacy',False),aliases=ALIASES.get(item['code'],[])))
out=root/'01_使用者端'/'校務單位清單.js'
out.write_text('/* Generated from official source lists; do not edit manually. */\nwindow.UNIBEAN_DIRECTORY = '+json.dumps(items,ensure_ascii=False,indent=2)+';\n',encoding='utf-8')
print('Updated',out, 'entries:',len(items))
