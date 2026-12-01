import importlib.util,json,tempfile,time,threading,unittest
from pathlib import Path

class ServiceTests(unittest.TestCase):
 def test_export_current_keeps_actual_earlier_clip_provenance(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   job={'id':'a'*32,'name':'demo','source_file':'source.mp4','source_sha256':'s','duration':100,'clips':[{'start':2,'end':14,'sha256':'x'},{'start':50,'end':65,'sha256':'y'}]}
   class Store:
    root=Path(d)/'jobs'
    def get(self,_):return job
   s=m.EditorService(Store());self.addCleanup(s.close);s.probe=lambda:{'ready':True};s._launch=lambda *args:None
   p=m.desktop_plan(job,Path(d)/'contexts');s.session.prepare(p)
   with s.session.lock:s.session.state.update(status='manual',runtime={'draft':'first'},history=[{'action':{'clip':0},'result':{'runtime':{'draft':'first'}}}]);s.session._save()
   result=s.export();self.assertEqual(result['plan']['selected'],[0]);self.assertEqual(result['plan']['steps'][0]['original_start'],2)
 def test_export_observation_failure_pauses_and_is_resumable(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   class Store:
    root=Path(d)/'jobs'
    def get(self,_):return {'id':'a'*32}
    def folder(self,_):return Path(d)
   calls=[]
   class Driver:
    def __init__(self,*args):pass
    def probe(self):return {'ready':True}
    def arm(self):pass
    def disarm(self):pass
    def activate(self):pass
    def assert_export_owner(self,r):pass
    def screenshot(self,p):pass
    def execute(self,a,r):
     calls.append(a['op'])
     if len(calls)==1:raise ValueError('incomplete output')
     return {'ok':True,'runtime':r}
   s=m.EditorService(Store(),driver_factory=Driver,context_builder=lambda *args:None,countdown=0);self.addCleanup(s.close)
   s.session.prepare({'id':'c'*24,'job_id':'a'*32,'steps':[{'op':'export_wait','clip':0}]})
   with s.session.lock:s.session.state['runtime']={'draft':'owned','export_submitted':True};s.session._save()
   s.session.resume(verified=True);s._launch({'id':'a'*32},False)
   deadline=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<deadline:time.sleep(.01)
   self.assertEqual(s.snapshot()['status'],'paused');self.assertIsNone(s.snapshot()['pending']);s.resume()
   deadline=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<deadline:time.sleep(.01)
   self.assertEqual(calls,['export_wait','export_wait']);self.assertEqual(s.snapshot()['status'],'complete')
 def test_takeover_during_export_submit_resumes_only_observation(self):
  m=self.module()
  from localclip.mac_editor import Interrupted
  with tempfile.TemporaryDirectory() as d:
   class Store:
    root=Path(d)/'jobs'
    def get(self,_):return {'id':'a'*32}
    def folder(self,_):return Path(d)
   calls=[]
   class Driver:
    def __init__(self,allowed,interrupt):self.interrupt=interrupt;self.mutation_sent=False
    def probe(self):return {'ready':True}
    def arm(self):pass
    def disarm(self):pass
    def activate(self):pass
    def assert_export_owner(self,r):pass
    def screenshot(self,p):pass
    def execute(self,a,r):
     calls.append(a['op'])
     if a['op']=='export_submit':self.mutation_sent=True;self.interrupt('manual');raise Interrupted()
     return {'ok':True,'runtime':r}
   s=m.EditorService(Store(),driver_factory=Driver,context_builder=lambda *args:None,countdown=0);self.addCleanup(s.close)
   s.session.prepare({'id':'b'*24,'job_id':'a'*32,'steps':[{'op':'export_submit','clip':0},{'op':'export_wait','clip':0}]})
   with s.session.lock:s.session.state['runtime']={'draft':'owned'};s.session._save()
   s.session.resume(verified=True);s._launch({'id':'a'*32},False)
   deadline=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<deadline:time.sleep(.01)
   self.assertEqual(s.snapshot()['status'],'manual');self.assertEqual(s.snapshot()['cursor'],1);self.assertIsNone(s.snapshot()['pending'])
   s.resume();deadline=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<deadline:time.sleep(.01)
   self.assertEqual(calls,['export_submit','export_wait']);self.assertEqual(s.snapshot()['status'],'complete')
 def module(self):
  self.assertIsNotNone(importlib.util.find_spec('localclip.editor_service'))
  from localclip import editor_service
  return editor_service
 def test_context_plan_keeps_absolute_origin_and_skips_empty_cuts(self):
  m=self.module();job={'id':'a'*32,'name':'demo','duration':100,'source_file':'source.mp4','source_sha256':'hash','clips':[{'start':0,'end':12,'sha256':'x'},{'start':84,'end':100,'sha256':'y'}]}
  p=m.desktop_plan(job,Path('/tmp/contexts'))
  self.assertEqual(p['clips'][1]['context_start'],82);self.assertEqual(p['clips'][1]['start'],84)
  first=[s['op'] for s in p['steps'] if s['clip']==0];second=[s['op'] for s in p['steps'] if s['clip']==1]
  self.assertNotIn('delete_head',first);self.assertNotIn('delete_tail',second);self.assertIn('delete_tail',first);self.assertIn('delete_head',second)
 def test_worker_pause_and_manual_takeover_stop_next_step_without_replay(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   class Store:
    root=Path(d)/'jobs'
    def get(self,_):return {'id':'a'*32,'name':'demo','duration':40,'source_file':'source.mp4','source_sha256':'hash','status':'complete','clips':[{'start':2,'end':14,'sha256':'x'}]}
    def folder(self,_):return Path(d)
   entered=threading.Event();leave=threading.Event();calls=[]
   class Driver:
    def __init__(self,allowed,interrupt):self.allowed=allowed;self.interrupt=interrupt;self.inputs=0
    def probe(self):return {'ready':True,'message':'ok'}
    def activate(self):pass
    def arm(self):pass
    def disarm(self):pass
    def home(self):return True
    def assert_project(self,r):pass
    def execute(self,a,r):calls.append(a['op']);entered.set();leave.wait(2);return {'ok':True,'runtime':{'draft':'test'}}
    def screenshot(self,p):pass
   s=m.EditorService(Store(),driver_factory=Driver,context_builder=lambda *args:None,countdown=0);self.addCleanup(s.close)
   s.start('a'*32);self.assertTrue(entered.wait(2));s.takeover();leave.set()
   end=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<end:time.sleep(.02)
   self.assertEqual(s.snapshot()['status'],'manual');self.assertEqual(len(calls),1);self.assertEqual(s.snapshot()['cursor'],1)
   s2=m.EditorSession(s.session.path);self.assertEqual(s2.snapshot()['status'],'manual')
 def test_unconfirmed_native_failure_is_not_resumable(self):
  m=self.module()
  from localclip.editor import EditorSession
  with tempfile.TemporaryDirectory() as d:
   s=EditorSession(Path(d)/'s.json');s.prepare({'id':'x','steps':[{'op':'split'}]});s.resume(verified=True);a=s.next_action();s.confirm(a['ticket'],{'ok':False,'reason':'unknown native result'})
   with self.assertRaises(ValueError):s.resume(verified=True)
 def test_start_cannot_replace_paused_plan(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   class Store:
    root=Path(d)/'jobs'
   s=m.EditorService(Store());self.addCleanup(s.close)
   s.session.prepare({'id':'keep','job_id':'a'*32,'steps':[{'op':'one'}]})
   s.probe=lambda:{'ready':True,'message':'ok'}
   with self.assertRaises(ValueError):s.start('b'*32)
   self.assertEqual(s.session.snapshot()['plan']['id'],'keep')
 def test_newer_stop_wins_over_older_start_or_resume_probe(self):
  m=self.module()
  for op in ('start','resume'):
   for stop in ('pause','takeover'):
    with self.subTest(op=op,stop=stop),tempfile.TemporaryDirectory() as d:
     job={'id':'a'*32,'name':'demo','duration':40,'source_file':'source.mp4','source_sha256':'hash','status':'complete','clips':[{'start':2,'end':14,'sha256':'x'}]}
     class Store:
      root=Path(d)/'jobs'
      def get(self,_):return job
      def folder(self,_):return Path(d)
     s=m.EditorService(Store());self.addCleanup(s.close)
     if op=='resume':s.session.prepare(m.desktop_plan(job,Path(d)/'contexts'))
     entered=threading.Event();leave=threading.Event();launched=[];errors=[]
     def probe():entered.set();leave.wait(2);return {'ready':True,'message':'ok'}
     s.probe=probe;s._launch=lambda *args:launched.append(args)
     def request():
      try:s.start(job['id']) if op=='start' else s.resume()
      except ValueError as e:errors.append(str(e))
     thread=threading.Thread(target=request);thread.start();self.assertTrue(entered.wait(1));getattr(s,stop)();leave.set();thread.join(2)
     self.assertFalse(launched);self.assertNotEqual(s.snapshot()['status'],'running');self.assertTrue(errors)
 def test_listener_is_armed_during_material_preparation_before_focus_activation(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   class Store:
    root=Path(d)/'jobs'
    def get(self,_):return {'id':'a'*32,'name':'demo','duration':40,'source_file':'source.mp4','source_sha256':'hash','status':'complete','clips':[{'start':2,'end':14,'sha256':'x'}]}
    def folder(self,_):return Path(d)
   events=[];drivers=[];building=threading.Event();leave=threading.Event()
   class Driver:
    def __init__(self,allowed,interrupt):self.interrupt=interrupt;drivers.append(self)
    def arm(self):events.append('armed')
    def disarm(self):events.append('disarmed')
    def activate(self):events.append('activated')
    def home(self):return True
   def builder(*args):events.append('preparing');building.set();leave.wait(2)
   s=m.EditorService(Store(),driver_factory=Driver,context_builder=builder,countdown=1);self.addCleanup(s.close);s.probe=lambda:{'ready':True,'message':'ok'}
   s.start('a'*32)
   try:
    self.assertTrue(building.wait(1));self.assertIn('armed',events);self.assertLess(events.index('armed'),events.index('preparing'));drivers[0].interrupt('manual input')
   finally:leave.set();s.close()
   end=time.monotonic()+2
   while s.snapshot()['worker_active'] and time.monotonic()<end:time.sleep(.02)
   self.assertNotIn('activated',events);self.assertEqual(s.snapshot()['status'],'manual');self.assertEqual(s.snapshot()['message'],'manual input')
