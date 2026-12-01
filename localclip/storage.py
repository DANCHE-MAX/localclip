"""Atomic private state and immutable streamed video imports."""
from datetime import datetime,timezone
import hashlib,json,os,re,shutil,uuid
from pathlib import Path

MAX_UPLOAD=20*1024**3
EXTENSIONS={'.mp4','.mov','.mkv','.m4v','.webm','.avi'}

def stamp():return datetime.now(timezone.utc).isoformat()
def digest(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def atomic_json(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
 temp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
 try:
  fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'w',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
  os.replace(temp,path)
 finally:
  if temp.exists():temp.unlink()

class Store:
 def __init__(self,root):self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
 def folder(self,job_id):
  if not isinstance(job_id,str) or not re.fullmatch(r'[a-f0-9]{32}',job_id):raise ValueError('任务编号无效')
  return self.root/job_id
 def get(self,job_id):return json.loads((self.folder(job_id)/'job.json').read_text())
 def put(self,job):atomic_json(self.folder(job['id'])/'job.json',job)
 def all(self):
  result=[]
  for p in self.root.glob('*/job.json'):
   try:result.append(json.loads(p.read_text()))
   except (OSError,ValueError):continue
  return sorted(result,key=lambda j:j.get('created_at',''),reverse=True)
 def upload(self,name,stream,length):
  from .media import probe
  if not isinstance(name,str) or not name or any(ord(c)<32 for c in name):raise ValueError('文件名无效')
  name=Path(name.replace('\\','/')).name;ext=Path(name).suffix.lower()
  if ext not in EXTENSIONS:raise ValueError('请选择 MP4、MOV、MKV、M4V、WebM 或 AVI 视频')
  if isinstance(length,bool) or not isinstance(length,int) or not 0<length<=MAX_UPLOAD:raise ValueError('文件须大于零且不超过 20 GB')
  job_id=uuid.uuid4().hex;folder=self.folder(job_id);folder.mkdir();source=folder/('source'+ext);remaining=length;h=hashlib.sha256()
  try:
   with source.open('xb') as out:
    while remaining:
     b=stream.read(min(1024*1024,remaining))
     if not b:raise ValueError('导入中断，请重新选择视频')
     out.write(b);h.update(b);remaining-=len(b)
   info=probe(source)
   if not info['audio'] or not info['video'] or info['duration']<10:raise ValueError('视频须含声音和画面，时长至少 10 秒')
   if info['duration']>24*3600:raise ValueError('单个视频最长支持 24 小时，请先拆分')
   job={'id':job_id,'name':name,'source_file':source.name,'source_sha256':h.hexdigest(),'duration':info['duration'],'size_bytes':length,'created_at':stamp(),'updated_at':stamp(),'status':'ready','phase':'待开始','progress':0,'clips':[],'rejected':[],'usage':[],'chunks_done':[],'bundle':None,'error':None}
   self.put(job);return job
  except Exception:
   shutil.rmtree(folder);raise
 def import_file(self,path):
  path=Path(path)
  with path.open('rb') as f:return self.upload(path.name,f,path.stat().st_size)
