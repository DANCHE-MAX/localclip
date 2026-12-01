"""Project-local settings; never return credentials to the browser."""
import json,os,threading
from pathlib import Path
from urllib.parse import urlsplit
from .storage import atomic_json

DEFAULTS={'endpoint':'https://ark.cn-beijing.volces.com/api/v3/responses','model':'doubao-seed-2-0-mini-260428','api_key':''}

class Settings:
 def __init__(self,data):self.path=Path(data)/'settings.json';self.lock=threading.RLock()
 def load(self):
  with self.lock:
   d={**DEFAULTS,**(json.loads(self.path.read_text()) if self.path.exists() else {})}
   d['api_key']=d.get('api_key') or os.environ.get('LOCALCLIP_API_KEY','').strip()
   return d
 def public(self):
  d=self.load();return {'endpoint':d['endpoint'],'model':d['model'],'key_configured':bool(d['api_key'])}
 def save(self,values):
  if not isinstance(values,dict):raise ValueError('配置格式无效')
  with self.lock:
   d=self.load()
   for name in ('endpoint','model'):
    if name in values:
     if not isinstance(values[name],str):raise ValueError('配置字段须为文字')
     d[name]=values[name].strip()
   u=urlsplit(d['endpoint'])
   if u.scheme!='https' or not u.hostname or u.username or u.password or u.query or u.fragment or not u.path.endswith('/responses'):
    raise ValueError('API 地址须为 HTTPS Responses 接口，且不含密钥或查询参数')
   if not d['model'] or len(d['model'])>200:raise ValueError('请填写可用的模型名称或接入点 ID')
   key=values.get('api_key','')
   if not isinstance(key,str) or len(key)>4096:raise ValueError('API Key 格式无效')
   if key.strip():d['api_key']=key.strip()
   if values.get('clear_key') is True:d['api_key']=''
   atomic_json(self.path,d)
   return self.public()
