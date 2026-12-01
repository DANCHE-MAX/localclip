"""One durable local queue; restart never auto-runs paid work."""
import fcntl,json,queue,threading
from .model import ModelClient
from .pipeline import run
from .storage import stamp

class Manager:
 def __init__(self,store,settings,client_factory=ModelClient):
  self.store=store;self.settings=settings;self.client_factory=client_factory;self.lock=threading.RLock();self.queue=queue.Queue();self.stop=threading.Event();self.active=None;self.closed=False;self.pending_settings={}
  self.owner=(store.root/'.manager.lock').open('a')
  try:fcntl.flock(self.owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:self.owner.close();raise RuntimeError('本项目已有一个服务正在运行，请回到原窗口') from None
  for job in store.all():
   if job.get('status') in ('running','queued','stopping') or job.get('worker_active'):
    job.update(status='paused',phase='上次运行已中断，点击继续处理',updated_at=stamp(),worker_active=False);store.put(job)
  self.worker=threading.Thread(target=self._work,daemon=True);self.worker.start()
 def start(self,job_id,options):
  with self.lock:
   if self.closed:raise ValueError('服务正在关闭')
   job=self.store.get(job_id)
   if self.active and self.active['id']==job_id:raise ValueError('任务仍在保存结果，请等待收尾完成后继续')
   for path in (self.store.folder(job_id)/'model_cache').glob('*.json'):
    try:receipt=json.loads(path.read_text())
    except (OSError,ValueError):raise ValueError('模型回执异常，请保留任务核对') from None
    if not isinstance(receipt,dict) or receipt.get('status')!='complete':raise ValueError('有模型请求结果未确认，请先核对回执，未重复提交')
   if job['status'] not in ('ready','paused','failed','partial_failed'):raise ValueError('任务已开始或已完成，请勿重复启动')
   settings=self.settings.load()
   if not settings['api_key']:raise ValueError('请先保存本项目的模型 API Key')
   options=options or job.get('options',{})
   maximum=options.get('max_clips',20);count=options.get('candidates_per_chunk',4)
   if any(isinstance(v,bool) or not isinstance(v,int) for v in (maximum,count)) or not 1<=maximum<=50 or not 1<=count<=8:raise ValueError('导出目标为 1–50 条，每段候选为 1–8 个')
   identity={'model':settings['model'],'endpoint':settings['endpoint']}
   if job.get('model_settings') and job['model_settings']!=identity:raise ValueError('模型配置已改变；请为新的配置导入一个新任务，避免混用审核结果')
   job.update(options={'max_clips':maximum,'candidates_per_chunk':count},model_settings=identity,status='queued',phase='已排队',error=None,updated_at=stamp());self.store.put(job);self.pending_settings[job_id]=dict(settings);self.queue.put(job_id);return job
 def cancel(self,job_id):
  with self.lock:
   job=self.store.get(job_id)
   if self.active and self.active['id']==job_id:
    self.stop.set();self.active.update(status='stopping',phase='等待当前请求结束后暂停');self.store.put(self.active);return self.active
   if job['status']=='queued':job.update(status='paused',phase='已取消排队');self.store.put(job);self.pending_settings.pop(job_id,None)
   return job
 def _work(self):
  while True:
   job_id=self.queue.get()
   if job_id is None:break
   with self.lock:
    if self.closed:continue
    job=self.store.get(job_id)
    if job['status']!='queued':continue
    self.stop.clear();self.active=job;job.update(status='running',phase='准备处理',worker_active=True);config=self.pending_settings.pop(job_id);self.store.put(job)
   try:
    folder=self.store.folder(job_id);client=self.client_factory(config,folder/'model_cache')
    def save():
     with self.lock:self.store.put(job)
    run(job,folder,client,save,self.stop.is_set)
   except Exception:
    job.update(status='partial_failed' if job['clips'] else 'failed',phase='任务未完成',error='处理启动失败，任务记录已保留');self.store.put(job)
   finally:
    with self.lock:
     job['worker_active']=False;self.store.put(job);self.active=None
 def close(self):
  with self.lock:self.closed=True;self.stop.set();self.queue.put(None)
  self.worker.join(timeout=1)
  if not self.worker.is_alive():fcntl.flock(self.owner,fcntl.LOCK_UN);self.owner.close()
