"""Serial visible editor workflow. Original media and human drafts are retained."""
import copy,json,os,subprocess,threading,time
from pathlib import Path
from .editor import EditorSession,make_plan
from .storage import atomic_json,digest
from .mac_editor import MacEditor,Interrupted
from .exports import EXPORT_OPS,export_file

LABELS={'new':'建立独立草稿','import_open':'打开素材导入','path_dialog':'选择本次素材','path_fill':'填写素材位置','path_go':'核对素材位置','import_confirm':'导入带余量素材','add':'放入可视化时间线','seek_end':'定位片尾剪点','split_end':'分割片尾','delete_tail':'移除片尾余量','seek_start':'定位片头剪点','split_start':'分割片头','delete_head':'移除片头余量','verify':'核对成片与来源'}
LABELS.update(dict(zip(EXPORT_OPS,['打开原生导出','选择独立成片目录','填写成片目录','核对成片目录','核对 MP4 导出设置','提交剪映原生导出','等待并核验原生成片','收起导出结果'])))


def desktop_plan(job,root,index=None):
 plan=make_plan(job);plan['source_file']=job['source_file'];plan['steps']=[]
 if index is not None:
  if isinstance(index,bool) or not isinstance(index,int) or not 0<=index<len(plan['clips']):raise ValueError('请选择有效切片')
  selected=[index]
 else:selected=list(range(len(plan['clips'])))
 for i in selected:
  c=plan['clips'][i];a,b=c['start'],c['end']
  if not 10<=b-a<=30:raise ValueError('剪映执行支持 10–30 秒的已审核连续片段')
  origin=max(0,a-2);limit=min(job['duration'],b+2)
  duration=round((limit-origin)*30)/30;start=round((a-origin)*30)/30;end=round((b-origin)*30)/30
  c.update(context_start=origin,context_duration=duration,context=str(Path(root)/plan['id']/f'LC_{job["id"][:6]}_{i+1:03}.mp4'),local_start=start,local_end=end)
  ops=['new','import_open','path_dialog','path_fill','path_go','import_confirm','add']
  if duration-end>.02:ops+=['seek_end','split_end','delete_tail']
  if start>.02:ops+=['seek_start','split_start','delete_head']
  ops+=['verify']+EXPORT_OPS
  plan['steps'] += [{'op':op,'clip':i,'context':c['context'],'start':start,'end':end,'duration':duration,'export_root':str(Path(root).parent/'exports'),'plan_id':plan['id'],'source_sha256':plan['source_sha256'],'original_start':a,'original_end':b} for op in ops]
 plan['selected']=selected
 return plan


def build_contexts(plan,job,folder,stopped):
 import imageio_ffmpeg
 from .media import probe
 source=folder/job['source_file']
 if digest(source)!=plan['source_sha256']:raise ValueError('原片已改变，未创建剪映工程')
 for i in plan['selected']:
  if stopped():raise Interrupted('已暂停准备素材')
  c=plan['clips'][i];target=Path(c['context']);target.parent.mkdir(parents=True,exist_ok=True);manifest=target.with_suffix('.json')
  if target.exists() and manifest.exists():
   saved=json.loads(manifest.read_text())
   if saved.get('sha256')!=digest(target):raise ValueError('剪映素材副本已改变，未继续')
  else:
   temp=target.with_name('.'+target.stem+'.partial.mp4')
   args=[imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error','-nostdin','-y','-ss',str(c['context_start']),'-i',str(source),'-t',str(c['context_duration']),'-map','0:v:0','-map','0:a:0','-vf','fps=30','-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(temp)]
   with subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL) as proc:
    while proc.poll() is None:
     if stopped():
      proc.terminate()
      try:proc.wait(timeout=3)
      except subprocess.TimeoutExpired:proc.kill();proc.wait()
      raise Interrupted('已暂停准备素材')
     time.sleep(.08)
    if proc.returncode:raise ValueError('剪映素材准备失败，原片保留')
   info=probe(temp)
   if not info['video'] or not info['audio'] or abs(info['duration']-c['context_duration'])>.1:raise ValueError('剪映素材时长核对失败')
   os.replace(temp,target);atomic_json(manifest,{'sha256':digest(target),'original_sha256':plan['source_sha256'],'original_start':c['context_start'],'original_end':c['context_start']+c['context_duration'],'clip_start':c['start'],'clip_end':c['end']})
  c['context_sha256']=digest(target)
  for step in plan['steps']:
   if step['clip']==i:step['context_sha256']=c['context_sha256']
 atomic_json(Path(plan['clips'][plan['selected'][0]]['context']).parent/'plan.json',plan)


class EditorService:
 def __init__(self,store,driver_factory=MacEditor,context_builder=build_contexts,countdown=3):
  self.store=store;self.root=store.root.parent/'editor';self.session=EditorSession(self.root/'active.json');self.lock=threading.RLock();self.control_lock=threading.RLock();self.control_revision=0;self.worker=None;self.closed=False;self.factory=driver_factory;self.builder=context_builder;self.countdown=countdown
 def snapshot(self):
  state=self.session.snapshot();state['worker_active']=bool(self.worker and self.worker.is_alive());state['screenshot']=bool(state.get('plan') and state.get('screenshot_plan_id')==state['plan']['id'] and (self.root/'latest.png').is_file());return state
 def probe(self):
  try:return self.factory(lambda:False,lambda _:None).probe()
  except (ValueError,OSError) as e:return {'ready':False,'message':str(e)}
 def _available(self):
  if self.closed:raise ValueError('服务正在关闭')
  if self.worker and self.worker.is_alive():raise ValueError('桌面执行仍在停止或收尾，请稍候')
 def start(self,job_id,index=None):
  with self.lock:
   self._available()
   with self.control_lock:revision=self.control_revision
   if self.session.snapshot()['status'] not in ('idle','complete'):raise ValueError('请先继续当前任务，或结束自动化并保留草稿后，再创建新任务')
   probe=self.probe()
   if not probe['ready']:raise ValueError(probe['message'])
   job=self.store.get(job_id)
   if job.get('worker_active') or job.get('status') in ('running','queued','stopping'):raise ValueError('请先等待当前筛选处理结束')
   plan=desktop_plan(job,self.root/'contexts',index)
   previous=self.session.snapshot()
   if previous.get('plan') and previous['status']=='complete':atomic_json(self.root/'history'/f'{previous["plan"]["id"]}.json',previous)
   with self.control_lock:
    if revision!=self.control_revision or self.closed:raise ValueError('已收到更新的暂停或接管指令，本次启动已取消')
    self.session.prepare(plan);self.session.resume(verified=True);self._launch(job,False)
   return self.snapshot()
 def resume(self):
  with self.lock:
   self._available()
   with self.control_lock:revision=self.control_revision
   state=self.session.snapshot();plan=state.get('plan')
   if not plan:raise ValueError('没有可继续的剪映任务')
   probe=self.probe()
   if not probe['ready']:raise ValueError(probe['message'])
   job=self.store.get(plan['job_id'])
   with self.control_lock:
    if revision!=self.control_revision or self.closed:raise ValueError('已收到更新的暂停或接管指令，本次继续已取消')
    self.session.resume(verified=True);self._launch(job,True)
   return self.snapshot()
 def export(self):
  """An explicit request to export the current owned draft, including human edits."""
  with self.lock:
   self._available()
   with self.control_lock:revision=self.control_revision
   old=self.session.snapshot()
   if old.get('pending') or old['status'] not in ('complete','manual','paused') or not old.get('runtime',{}).get('draft'):raise ValueError('请先保留并核对本次专用草稿')
   p=self.probe()
   if not p['ready']:raise ValueError(p['message'])
   job=self.store.get(old['plan']['job_id'])
   if job.get('worker_active') or job.get('status') in ('queued','running','stopping'):raise ValueError('请等待本视频筛选处理结束后再导出')
   current=next((h['action']['clip'] for h in reversed(old.get('history',[])) if h.get('result',{}).get('runtime',{}).get('draft')==old['runtime']['draft'] and 'clip' in h.get('action',{})),None)
   if current is None:raise ValueError('当前专用草稿的来源切片无法确认，未导出')
   plan=desktop_plan(job,self.root/'contexts',current)
   plan['steps']=[s for s in plan['steps'] if s['op'] in EXPORT_OPS];plan['export_only']=True
   runtime=copy.deepcopy(old['runtime']);runtime.pop('export_submitted',None);runtime.pop('export_path',None);runtime.pop('export_bound',None)
   atomic_json(self.root/'history'/f'{old["plan"]["id"]}.json',old)
   with self.control_lock:
    if revision!=self.control_revision or self.closed:raise ValueError('已收到新的暂停或接管指令，未启动导出')
    # Explicit export replaces the stopped session, never an active worker.
    self.session.state={'status':'idle','cursor':0,'plan':None,'pending':None,'history':[]}
    self.session.prepare(plan)
    with self.session.lock:self.session.state['runtime']=runtime;self.session._save()
    self.session.resume(verified=True);self._launch(job,False)
   return self.snapshot()
 def export_file(self,plan_id,clip):return export_file(self.root/'exports',plan_id,clip)
 def _launch(self,job,resuming):
  self.worker=threading.Thread(target=self._work,args=(job,resuming),daemon=True);self.worker.start()
 def pause(self):
  with self.control_lock:self.control_revision+=1;self.session.pause()
  if self.session.snapshot().get('runtime',{}).get('export_submitted'):self._message('已暂停自动操作；剪映编码可能继续，明确继续后只核对成片')
  return self.snapshot()
 def takeover(self):
  with self.control_lock:self.control_revision+=1;self.session.takeover()
  return self.snapshot()
 def _message(self,message):
  with self.session.lock:self.session.state['message']=message;self.session._save()
 def _running(self):return not self.closed and self.session.snapshot()['status']=='running'
 def _manual(self,reason):
  self.takeover();self._message(reason+('；剪映编码可能继续，恢复后只核对成片' if self.session.snapshot().get('runtime',{}).get('export_submitted') else ''))
 def _work(self,job,resuming):
  driver=None;action=None
  try:
   driver=self.factory(self._running,self._manual);driver.arm()
   if not self._running():return
   plan=self.session.snapshot()['plan'];self._message('正在准备剪映原生导出' if plan.get('export_only') else '正在准备带前后余量的剪映素材，原片保留')
   if not plan.get('export_only'):self.builder(plan,job,self.store.folder(job['id']),lambda:not self._running())
   with self.session.lock:self.session.state['plan']=plan;self.session._save()
   if not self._running():return
   self._message(f'{self.countdown} 秒后切到剪映；按 Esc 或操作键鼠即可接管')
   end=time.monotonic()+self.countdown
   while time.monotonic()<end:
    if not self._running():return
    time.sleep(.04)
   if not self._running():return
   driver.activate()
   if not self._running():return
   state=self.session.snapshot();runtime=state.get('runtime',{})
   try:
    if plan.get('export_only') or (state['cursor']<len(plan['steps']) and plan['steps'][state['cursor']]['op'].startswith('export_')):
     if plan.get('export_only') and not runtime.get('export_bound'):
      runtime=driver.bind_export(runtime)
      with self.session.lock:self.session.state['runtime']=runtime;self.session._save()
     else:driver.assert_export_owner(runtime)
    elif runtime.get('draft'):driver.assert_project(runtime)
    elif not driver.home():raise ValueError('请先回到剪映首页，再明确点击继续')
   except ValueError as e:self.session.pause();self._message(str(e));return
   while self._running():
    action=self.session.next_action()
    if not action:break
    if not self.session.input_allowed(action['ticket']):self.session.cancel_intent(action['ticket']);break
    self._message(f'第 {action["clip"]+1} 条 · '+LABELS[action['op']]);before=getattr(driver,'inputs',0)
    try:result=driver.execute(action,runtime)
    except Interrupted:
     if action['op']=='export_submit' and getattr(driver,'mutation_sent',False):
      runtime={**runtime,'export_submitted':True};self.session.confirm(action['ticket'],{'ok':True,'runtime':runtime,'submission_unconfirmed':True});self._message('已停止自动操作；剪映可能继续编码，明确继续后只核对成片，不重复导出')
     elif not getattr(driver,'mutation_sent',False):
      self.session.cancel_intent(action['ticket'])
     else:self.session.confirm(action['ticket'],{'ok':False,'reason':'暂停时当前单步结果未确认；保留工程，请人工核对，未自动重放'})
     action=None;break
    self.session.confirm(action['ticket'],result);runtime=result.get('runtime',runtime)
    if action['op']=='verify':
     with self.session.lock:
      self.session.state.setdefault('completed_drafts',[]).append({'clip':action['clip'],'draft':runtime['draft'],'original_start':plan['clips'][action['clip']]['start'],'original_end':plan['clips'][action['clip']]['end']});self.session._save()
    shot=self.root/f'.screen-{action["ticket"]}.png';driver.screenshot(shot)
    if shot.is_file():
     os.replace(shot,self.root/'latest.png')
     with self.session.lock:self.session.state['screenshot_plan_id']=plan['id'];self.session._save()
    action=None
    end=time.monotonic()+.45
    while time.monotonic()<end and self._running():time.sleep(.03)
  except Interrupted:pass
  except Exception as e:
   message=str(e) if isinstance(e,(ValueError,OSError)) else '桌面执行异常，已保留记录；请查看本地执行记录'
   if action and action['op'] in ('export_wait','export_folder_confirm'):self.session.cancel_intent(action['ticket']);self.session.pause();self._message(message+'；可明确继续核对结果，未重复提交')
   elif action and self.session.snapshot().get('pending'):self.session.confirm(action['ticket'],{'ok':False,'reason':message})
   else:self.session.pause();self._message(message)
  finally:
   if driver:driver.disarm()
 def release(self):
  with self.lock:
   self._available();state=self.session.snapshot()
   if state['status']=='running':raise ValueError('请先暂停或人工接管')
   if state.get('plan'):atomic_json(self.root/'history'/f'{state["plan"]["id"]}.json',state)
   with self.session.lock:self.session.state={'status':'idle','cursor':0,'plan':None,'pending':None,'history':[],'message':'自动化已结束；草稿、素材和执行记录均已保留'};self.session._save()
   return self.snapshot()
 def close(self):
  with self.control_lock:self.control_revision+=1;self.closed=True;self.session.pause()
  if self.worker:self.worker.join(timeout=3)
