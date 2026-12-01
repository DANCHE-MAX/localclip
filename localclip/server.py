"""Loopback-only HTTP app; mutation token, Origin and path confinement checks."""
import hashlib,hmac,json,mimetypes,re,secrets,shutil
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs,unquote,urlsplit,quote
from .config import Settings
from .storage import Store,MAX_UPLOAD
from .jobs import Manager
from .editor_service import EditorService

STATIC=Path(__file__).parent/'static'

class Handler(BaseHTTPRequestHandler):
 server_version='Localclip/0.1'
 def log_message(self,*args):pass
 def _host(self):
  allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
  if self.headers.get('Host') not in allowed:raise PermissionError('仅允许本机访问')
  return allowed
 def _write_guard(self):
  allowed=self._host();origin=self.headers.get('Origin')
  if origin and origin not in {'http://'+h for h in allowed}:raise PermissionError('拒绝跨站请求')
  if not hmac.compare_digest(self.headers.get('X-Localclip-Token',''),self.server.token):raise PermissionError('页面会话已过期，请刷新后再操作')
 def _headers(self,status,ctype,length,extra=None):
  self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(length));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','same-origin');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self' blob:; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
  for k,v in (extra or {}).items():self.send_header(k,v)
  self.end_headers()
 def _json(self,status,value):
  b=json.dumps(value,ensure_ascii=False,allow_nan=False).encode();self._headers(status,'application/json; charset=utf-8',len(b));self.wfile.write(b)
 def _length(self,maximum):
  try:value=int(self.headers.get('Content-Length','-1'))
  except ValueError:raise ValueError('请求长度无效') from None
  if not 0<=value<=maximum:raise ValueError('请求大小超出限制')
  return value
 def _body(self):
  value=json.loads(self.rfile.read(self._length(1024*1024)) or b'{}')
  if not isinstance(value,dict):raise ValueError('请求格式无效')
  return value
 def do_GET(self):
  try:
   self._host();path=unquote(urlsplit(self.path).path)
   if path=='/api/bootstrap':return self._json(200,{'token':self.server.token,'settings':self.server.settings.public(),'app':'localclip','version':'0.3.0'})
   if path=='/api/health':return self._json(200,{'app':'localclip','status':'ok','version':'0.3.0','project_id':self.server.project_id})
   if path=='/api/editor':return self._json(200,self.server.editor.snapshot())
   if path=='/api/editor/screenshot':return self._file(self.server.editor.root/'latest.png')
   match=re.fullmatch(r'/api/editor/exports/([a-f0-9]{24})/(\d{1,2})',path)
   if match:return self._file(self.server.editor.export_file(match[1],int(match[2])),download='download' in parse_qs(urlsplit(self.path).query))
   if path=='/api/jobs':return self._json(200,self.server.store.all())
   match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})',path)
   if match:return self._json(200,self.server.store.get(match[1]))
   if path.startswith('/media/'):
    parts=path.split('/')[2:]
    if len(parts) not in (2,3) or any(x in ('','..','.') for x in parts):raise FileNotFoundError()
    folder=self.server.store.folder(parts[0]);job=self.server.store.get(parts[0]);tail=parts[1:]
    allowed={job['source_file'],'report.json','clips.zip'}
    if len(tail)==1 and tail[0] not in allowed:raise FileNotFoundError()
    if len(tail)==2 and (tail[0]!='clips' or tail[1] not in {c['file'] for c in job['clips']}):raise FileNotFoundError()
    target=folder.joinpath(*tail)
    if not target.resolve().is_relative_to(folder.resolve()) or target.is_symlink():raise FileNotFoundError()
    return self._file(target,download=target.suffix in ('.zip','.json'))
   files={'/':'index.html','/app.js':'app.js','/style.css':'style.css'}
   if path in files:return self._file(STATIC/files[path])
   raise FileNotFoundError()
  except PermissionError as e:self._json(403,{'error':str(e)})
  except (FileNotFoundError,ValueError,KeyError):self._json(404,{'error':'未找到该任务或文件'})
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception:self._json(500,{'error':'读取失败，请刷新页面'})
 def _file(self,path,download=False):
  path=Path(path)
  if not path.is_file():raise FileNotFoundError()
  size=path.stat().st_size;start=0;end=size-1;status=200;extra={'Accept-Ranges':'bytes'}
  requested=self.headers.get('Range')
  if requested:
   m=re.fullmatch(r'bytes=(\d*)-(\d*)',requested)
   if not m or not any(m.groups()):return self._range_error(size)
   if not m[1]:start=max(0,size-int(m[2]))
   else:start=int(m[1])
   if m[1] and m[2]:end=min(end,int(m[2]))
   if start>end or start>=size:return self._range_error(size)
   status=206;extra['Content-Range']=f'bytes {start}-{end}/{size}'
  if download:extra['Content-Disposition']="attachment; filename*=UTF-8''"+quote(path.name)
  content_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
  if path.suffix in ('.html','.js','.css'):content_type+='; charset=utf-8'
  self._headers(status,content_type,max(0,end-start+1),extra)
  with path.open('rb') as f:
   f.seek(start);remaining=end-start+1
   while remaining>0:
    chunk=f.read(min(1024*1024,remaining))
    if not chunk:break
    self.wfile.write(chunk);remaining-=len(chunk)
 def _range_error(self,size):self._headers(416,'text/plain',0,{'Content-Range':f'bytes */{size}'})
 def do_POST(self):
  try:
   self._write_guard();url=urlsplit(self.path);path=url.path
   editor_match=re.fullmatch(r'/api/editor/(probe|start|pause|takeover|resume|release|export)',path)
   if editor_match:
    op=editor_match[1];body=self._body()
    if op=='start':result=self.server.editor.start(body.get('job_id'),body.get('clip_index'))
    else:result=getattr(self.server.editor,op)()
    return self._json(200,result)
   if path=='/api/settings':return self._json(200,self.server.settings.save(self._body()))
   if path=='/api/videos':
    name=parse_qs(url.query).get('filename',[''])[0];length=self._length(MAX_UPLOAD)
    if shutil.disk_usage(self.server.store.root).free<length+256*1024**2:raise ValueError('可用磁盘空间不足，请释放空间后再导入')
    return self._json(201,self.server.store.upload(name,self.rfile,length))
   match=re.fullmatch(r'/api/jobs/([a-f0-9]{32})/(start|pause)',path)
   if match:
    if match[2]=='start':result=self.server.manager.start(match[1],self._body())
    else:self._body();result=self.server.manager.cancel(match[1])
    return self._json(200,result)
   self._json(404,{'error':'未找到该操作'})
  except PermissionError as e:self._json(403,{'error':str(e)})
  except (ValueError,FileNotFoundError,KeyError) as e:self._json(400,{'error':str(e) if not isinstance(e,FileNotFoundError) else '任务不存在'})
  except (BrokenPipeError,ConnectionResetError):pass
  except Exception:self._json(500,{'error':'操作未完成，请检查视频和磁盘空间'})

def make_server(data_root,port=8769,client_factory=None):
 server=ThreadingHTTPServer(('127.0.0.1',port),Handler);server.daemon_threads=True;server.token=secrets.token_urlsafe(32);server.project_id=hashlib.sha256(str(Path(data_root).resolve()).encode()).hexdigest()[:20]
 try:
  server.store=Store(Path(data_root)/'jobs');server.settings=Settings(data_root)
  kwargs={'client_factory':client_factory} if client_factory else {};server.manager=Manager(server.store,server.settings,**kwargs);server.editor=EditorService(server.store)
 except Exception:server.server_close();raise
 return server
