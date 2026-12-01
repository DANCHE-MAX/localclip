"""Single-submission Responses transport with durable unknown-result protection."""
import base64,fcntl,hashlib,json,time,urllib.request,urllib.error
from pathlib import Path
from .storage import atomic_json,stamp

def decode_json(text):
 def bad(_):raise ValueError('非有限数值')
 value=json.loads(text,parse_constant=bad)
 if not isinstance(value,dict):raise ValueError('Model result must be an object')
 return value

class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None

class ModelClient:
 def __init__(self,settings,cache,transport=None):
  self.settings=settings;self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True);self.transport=transport or self._send;self.usage=[]
 def _send(self,body):
  req=urllib.request.Request(self.settings['endpoint'],data=json.dumps(body,ensure_ascii=False).encode(),headers={'Authorization':'Bearer '+self.settings['api_key'],'Content-Type':'application/json'})
  with urllib.request.build_opener(NoRedirect()).open(req,timeout=240) as response:return json.load(response)
 def review(self,prompt,audio=None,images=(),max_output_tokens=4000,schema=None):
  content=[]
  if audio:
   content.append({'type':'input_audio','audio_url':'data:audio/wav;base64,'+base64.b64encode(Path(audio).read_bytes()).decode()})
  content.extend({'type':'input_image','image_url':'data:image/jpeg;base64,'+base64.b64encode(Path(p).read_bytes()).decode()} for p in images)
  content.append({'type':'input_text','text':prompt})
  body={'model':self.settings['model'],'thinking':{'type':'disabled'},'max_output_tokens':max_output_tokens,'input':[{'role':'user','content':content}],'text':{'format':{'type':'json_schema','name':'localclip_result','strict':True,'schema':schema} if schema else {'type':'json_object'}}}
  key=hashlib.sha256((self.settings['endpoint']+'\n'+json.dumps(body,sort_keys=True,ensure_ascii=False)).encode()).hexdigest();path=self.cache/(key+'.json')
  with (self.cache/(key+'.lock')).open('a') as lock:
   fcntl.flock(lock,fcntl.LOCK_EX)
   if path.exists():
    receipt=json.loads(path.read_text())
    if receipt.get('status')!='complete':raise RuntimeError('上次模型请求未确认成功，已阻止重复提交；请核对模型回执后处理')
    self._usage(receipt);return receipt['decision']
   receipt={'status':'sending','request_key':key,'requested_model':self.settings['model'],'submitted_at':stamp()};atomic_json(path,receipt);started=time.monotonic()
   try:result=self.transport(body)
   except urllib.error.HTTPError as error:
    receipt.update(status='http_error',http_status=error.code);atomic_json(path,receipt);raise RuntimeError('模型接口返回 HTTP '+str(error.code)+'，已保存请求记录且未自动重试') from None
   except Exception:
    receipt.update(status='result_uncertain');atomic_json(path,receipt);raise RuntimeError('模型连接中断或超时，结果未确认；未自动重试，请保留任务核对') from None
   receipt.update(response=result,returned_model=result.get('model'),usage=result.get('usage',{}),response_id=result.get('id'),elapsed_seconds=round(time.monotonic()-started,3));atomic_json(path,receipt)
   if result.get('status')!='completed':
    receipt['status']='incomplete';atomic_json(path,receipt);raise RuntimeError('模型响应未完整完成，已保留回执且未重试')
   text='\n'.join(c.get('text','') for item in result.get('output',[]) for c in item.get('content',[]) if c.get('type')=='output_text')
   try:decision=decode_json(text.strip())
   except (ValueError,TypeError):
    receipt['status']='invalid_json';atomic_json(path,receipt);raise RuntimeError('模型返回格式不正确，已保存原始回执且未重复请求') from None
   receipt.update(status='complete',decision=decision);atomic_json(path,receipt);self._usage(receipt);return decision
 def _usage(self,receipt):
  if not any(r['request_key']==receipt['request_key'] for r in self.usage):self.usage.append({'request_key':receipt['request_key'],**receipt.get('usage',{}),'response_id':receipt.get('response_id'),'returned_model':receipt.get('returned_model')})
