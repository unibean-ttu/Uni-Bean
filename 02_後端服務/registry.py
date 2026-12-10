"""Uni-Bean 校網來源單一設定中心。設定檔只由專案管理者維護。"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
import json

CATALOGS = {
 'admin':'01_行政處室網站清單.json',
 'academic':'02_學術單位網站清單.json',
 'student_service':'03_學生服務網站清單.json',
 'campus':'05_其他校務資訊來源.json',
}

@dataclass(frozen=True)
class Source:
 code:str
 name:str
 label:str
 url:str
 category:str


def university_host(url: str) -> bool:
 try:
  p=urlparse(url)
  host=(p.hostname or '').lower()
  return bool(p.scheme=='https' and (host=='ttu.edu.tw' or host.endswith('.ttu.edu.tw')) and not p.username and not p.password and p.port in (None,443))
 except ValueError:
  return False


def load_registry(root:Path) -> dict:
 folder=root/'04_爬蟲與同步'
 catalogs={}
 codes=set()
 for kind,filename in CATALOGS.items():
  records=json.loads((folder/filename).read_text(encoding='utf-8-sig'))
  if not isinstance(records,list):raise ValueError(filename+' must contain a list')
  for item in records:
   if item['code'] in codes:raise ValueError('Repeated source code: '+item['code'])
   codes.add(item['code'])
   # Special non-university alumni association link: navigation only.
   if not university_host(item['url']) and item['code']!='ADM-17':
    raise ValueError('Unapproved source URL: '+item['url'])
   if item.get('crawl_enabled') and not university_host(item['url']):
    raise ValueError('Crawler source cannot leave university domain')
  catalogs[kind]=records
 offices=[]
 for kind in ('admin','academic','student_service'):
  for item in catalogs[kind]:
   offices.append(dict(code=item['code'],name=item['name'],type=kind,
    desc=item['description'],url=item['url'],q=f"{item['name']}相關服務與辦理方式？",
    validation=item.get('validation','待查'),legacy=item.get('legacy',False)))
 crawl=[]
 hosts=set()
 for kind in ('campus','admin','academic'):
  for item in catalogs[kind]:
   if not item.get('crawl_enabled'):continue
   host=urlparse(item['url']).hostname
   if host in hosts:continue
   hosts.add(host)
   crawl.append(Source(item['code'],item['name'],kind,item['url'],kind))
 return {'catalogs':catalogs,'offices':offices,'crawl_sources':crawl,
         'all_entries':[e for category in catalogs.values() for e in category],
         'counts':{kind:len(value) for kind,value in catalogs.items()}}
