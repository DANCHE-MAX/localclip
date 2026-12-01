"""Durable editor intent log. No desktop input is replayed after interruption."""
import copy, math, secrets, threading
from pathlib import Path
from .storage import atomic_json, stamp


def make_plan(job):
 clips=[]
 for c in job.get('clips',[]):
  a,b=c.get('start'),c.get('end')
  if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in (a,b)) or not 0<=a<b<=job['duration']:
   raise ValueError('剪点超出原片范围')
  clips.append({'start':a,'end':b,'sha256':c['sha256']})
 if not clips:raise ValueError('还没有已审核的切片，请先完成筛选')
 return {'id':secrets.token_hex(12),'job_id':job['id'],'source_sha256':job['source_sha256'],'name':job['name'],'clips':clips,'steps':[]}


class EditorSession:
 def __init__(self,path):
  import json
  self.path=Path(path);self.lock=threading.RLock()
  self.state={'status':'idle','cursor':0,'plan':None,'pending':None,'history':[],'message':'等待选择已审核切片'}
  if self.path.exists():
   try:self.state=json.loads(self.path.read_text())
   except (ValueError,OSError):raise ValueError('剪映执行记录损坏，请保留记录核对') from None
   if (self.state.get('pending') or {}).get('op')=='export_submit':
    self.state.setdefault('runtime',{})['export_submitted']=True
    self.state['history'].append({'action':self.state['pending'],'result':{'submission_uncertain':True},'at':stamp()})
    self.state.update(status='paused',pending=None,cursor=self.state['cursor']+1,message='上次导出提交待核对；明确继续后仅检查成片，不重复提交')
   elif (self.state.get('pending') or {}).get('op')=='export_wait':self.state.update(status='paused',pending=None,message='上次导出观察已中断，明确继续后只核对原生成片')
   elif (self.state.get('pending') or {}).get('op')=='export_folder_confirm':self.state.update(status='paused',pending=None,message='导出目录待核对；明确继续后检查当前窗口，不提交导出')
   elif self.state.get('pending'):self.state.update(status='uncertain',message='上次桌面操作结果未确认，禁止自动重放')
   elif self.state['status']=='running':self.state.update(status='paused',message='服务已重启，等待人工核对后继续')
   self._save()
 def _save(self):self.state['updated_at']=stamp();atomic_json(self.path,self.state)
 def snapshot(self):
  with self.lock:return copy.deepcopy(self.state)
 def prepare(self,plan):
  with self.lock:
   if self.state['status'] in ('running','manual','uncertain') or self.state['pending']:raise ValueError('请先处理当前剪映工程，不能覆盖执行记录')
   self.state={'status':'paused','cursor':0,'plan':copy.deepcopy(plan),'pending':None,'history':[],'message':'计划已准备，等待开始'};self._save()
 def pause(self):
  with self.lock:
   if self.state['status'] not in ('manual','uncertain','complete','idle'):self.state.update(status='paused',message='已暂停桌面输入')
   self._save()
 def takeover(self):
  with self.lock:
   if self.state['status'] not in ('idle','complete','uncertain'):self.state.update(status='manual',message='人工接管中；自动化保持停止')
   self._save()
 def resume(self,verified=False):
  with self.lock:
   if not verified or not self.state['plan'] or self.state['pending'] or self.state['status'] not in ('paused','manual'):raise ValueError('请先核对当前工程；未确认的操作不能自动续跑')
   self.state.update(status='running',message='正在逐步执行');self._save()
 def next_action(self):
  with self.lock:
   if self.state['status']!='running' or self.state['pending']:return None
   steps=self.state['plan']['steps'];cursor=self.state['cursor']
   if cursor>=len(steps):self.state.update(status='complete',message='剪映原生成片已导出并核验，可预览下载或继续编辑' if self.state.get('completed_exports') else '可视化剪辑已完成，可在剪映继续编辑');self._save();return None
   action={**steps[cursor],'ticket':secrets.token_hex(12)};self.state['pending']=action;self._save();return copy.deepcopy(action)
 def input_allowed(self,ticket):
  with self.lock:return self.state['status']=='running' and (self.state.get('pending') or {}).get('ticket')==ticket
 def cancel_intent(self,ticket):
  with self.lock:
   if (self.state.get('pending') or {}).get('ticket')==ticket:self.state['pending']=None;self._save()
 def confirm(self,ticket,result):
  with self.lock:
   pending=self.state.get('pending')
   if not pending or pending['ticket']!=ticket:raise ValueError('操作回执与当前步骤不一致')
   self.state['history'].append({'action':pending,'result':result,'at':stamp()})
   if result.get('ok'):
    self.state['cursor']+=1;self.state['pending']=None
    if 'runtime' in result:self.state['runtime']=copy.deepcopy(result['runtime'])
    if result.get('export'):self.state.setdefault('completed_exports',[]).append(copy.deepcopy(result['export']))
   else:self.state.update(status='uncertain',message=result.get('reason','桌面结果未确认，已停止'))
   self._save()
