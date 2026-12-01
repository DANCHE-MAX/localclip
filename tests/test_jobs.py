import importlib,importlib.util,tempfile,time,unittest
from pathlib import Path
from helpers import make_video,FakeModel
from localclip.storage import Store
from localclip.config import Settings

class JobTests(unittest.TestCase):
 def manager(self,*args,**kwargs):
  self.assertIsNotNone(importlib.util.find_spec('localclip.jobs'),'Serial jobs required')
  return importlib.import_module('localclip.jobs').Manager(*args,**kwargs)
 def test_missing_key_blocks_start_and_restart_marks_interrupted(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=Store(root/'jobs');settings=Settings(root);job=store.import_file(make_video(root/'demo.mp4'))
   manager=self.manager(store,settings,client_factory=lambda *_:FakeModel())
   with self.assertRaises(ValueError):manager.start(job['id'],{})
   job['status']='running';store.put(job);manager.close()
   again=self.manager(store,settings,client_factory=lambda *_:FakeModel());self.assertEqual(store.get(job['id'])['status'],'paused');again.close()
 def test_completed_job_cannot_be_started_again(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=Store(root/'jobs');settings=Settings(root);settings.save({'api_key':'test'})
   job=store.import_file(make_video(root/'demo.mp4'));manager=self.manager(store,settings,client_factory=lambda *_:FakeModel())
   manager.start(job['id'],{'max_clips':2,'candidates_per_chunk':2})
   until=time.monotonic()+8
   while time.monotonic()<until and store.get(job['id'])['status'] in ('queued','running'):time.sleep(.02)
   self.assertEqual(store.get(job['id'])['status'],'complete')
   with self.assertRaises(ValueError):manager.start(job['id'],{})
   manager.close()
 def test_queued_job_freezes_model_and_endpoint(self):
  from unittest.mock import patch
  import threading
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=Store(root/'jobs');settings=Settings(root);settings.save({'api_key':'key-A','model':'model-A'})
   source=make_video(root/'demo.mp4');first=store.import_file(source);second=store.import_file(source);entered=threading.Event();release=threading.Event();seen=[]
   def factory(config,cache):seen.append(dict(config));return FakeModel()
   def work(job,folder,client,update,stop):
    if job['id']==first['id']:entered.set();release.wait(5)
    job['status']='complete';update();return job
   with patch('localclip.jobs.run',side_effect=work):
    manager=self.manager(store,settings,client_factory=factory)
    try:
     manager.start(first['id'],{});self.assertTrue(entered.wait(2));manager.start(second['id'],{})
     settings.save({'model':'model-B','endpoint':'https://another.example/responses','api_key':'key-B'});release.set();until=time.monotonic()+3
     while time.monotonic()<until and store.get(second['id'])['status']!='complete':time.sleep(.02)
     self.assertEqual([x['model'] for x in seen],['model-A','model-A']);self.assertEqual(seen[1]['api_key'],'key-A')
    finally:release.set();manager.close()
 def test_continue_is_blocked_until_previous_export_has_finished(self):
  from unittest.mock import patch
  import threading
  from localclip.pipeline import export as real_export
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=Store(root/'jobs');settings=Settings(root);settings.save({'api_key':'test'});job=store.import_file(make_video(root/'demo.mp4'))
   asr_started=threading.Event();release_asr=threading.Event();in_export=threading.Event();release_export=threading.Event()
   class WaitingModel(FakeModel):
    def review(self,prompt,**kwargs):
     if 'automatic speech recognition' in prompt:asr_started.set();release_asr.wait(5)
     return super().review(prompt,**kwargs)
   def blocked_export(job,folder):
    if job['status']=='paused':in_export.set();release_export.wait(5)
    return real_export(job,folder)
   with patch('localclip.pipeline.export',side_effect=blocked_export):
    manager=self.manager(store,settings,client_factory=lambda *_:WaitingModel())
    try:
     manager.start(job['id'],{});self.assertTrue(asr_started.wait(2));manager.cancel(job['id']);release_asr.set();self.assertTrue(in_export.wait(3))
     with self.assertRaisesRegex(ValueError,'保存|收尾'):manager.start(job['id'],{})
    finally:release_asr.set();release_export.set();manager.close()
 def test_unresolved_receipt_blocks_continue_even_if_input_request_hash_changes(self):
  import json
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);store=Store(root/'jobs');settings=Settings(root);settings.save({'api_key':'test'});job=store.import_file(make_video(root/'demo.mp4'));job['status']='failed';store.put(job)
   cache=store.folder(job['id'])/'model_cache';cache.mkdir();(cache/'old.json').write_text(json.dumps({'status':'result_uncertain'}))
   manager=self.manager(store,settings,client_factory=lambda *_:FakeModel())
   try:
    with self.assertRaisesRegex(ValueError,'未确认|回执'):manager.start(job['id'],{})
   finally:manager.close()
