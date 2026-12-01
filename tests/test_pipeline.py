import importlib,importlib.util,json,tempfile,unittest,zipfile
from pathlib import Path
from helpers import make_video,FakeModel
from localclip.storage import Store,digest

class PipelineTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.source=make_video(Path(cls.tmp.name)/'demo.mp4')
 @classmethod
 def tearDownClass(cls):cls.tmp.cleanup()
 def runner(self):
  self.assertIsNotNone(importlib.util.find_spec('localclip.pipeline'),'Independent video pipeline required')
  return importlib.import_module('localclip.pipeline').run
 def test_real_media_end_to_end_with_simulated_model(self):
  runner=self.runner()
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d)/'jobs');job=store.import_file(self.source);job['options']={'max_clips':20,'candidates_per_chunk':4}
   original=digest(self.source);client=FakeModel();result=runner(job,store.folder(job['id']),client,lambda:store.put(job),lambda:False)
   self.assertEqual(result['status'],'complete');self.assertTrue(result['scan_complete']);self.assertEqual(len(result['clips']),1)
   clip=result['clips'][0];self.assertAlmostEqual(clip['start'],1,delta=.2);self.assertLessEqual(clip['end'],20);self.assertEqual(digest(self.source),original)
   from localclip.media import probe
   info=probe(store.folder(job['id'])/'clips'/clip['file']);self.assertTrue(info['audio']);self.assertLessEqual(info['duration'],30)
   with zipfile.ZipFile(store.folder(job['id'])/result['bundle']) as z:
    self.assertIsNone(z.testzip());manifest=json.loads(z.read('manifest.json'));self.assertEqual(manifest['source_sha256'],job['source_sha256']);self.assertEqual(len(manifest['clips']),1)
   self.assertEqual(len(client.calls),3)
 def test_rejection_is_complete_zero_output_not_failure(self):
  runner=self.runner()
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d)/'jobs');job=store.import_file(self.source);job['options']={'max_clips':20,'candidates_per_chunk':4}
   result=runner(job,store.folder(job['id']),FakeModel(reject=True),lambda:store.put(job),lambda:False)
   self.assertEqual(result['status'],'no_qualifying_clips');self.assertEqual(len(result['rejected']),1);self.assertIsNone(result['bundle'])
 def test_model_failure_is_failed_and_keeps_original(self):
  runner=self.runner()
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d)/'jobs');job=store.import_file(self.source);job['options']={'max_clips':20,'candidates_per_chunk':4}
   result=runner(job,store.folder(job['id']),FakeModel(fail=True),lambda:store.put(job),lambda:False)
   self.assertEqual(result['status'],'failed');self.assertIn('模拟模型失败',result['error']);self.assertTrue((store.folder(job['id'])/job['source_file']).is_file())
 def test_cancel_stops_before_any_model_request(self):
  runner=self.runner()
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d)/'jobs');job=store.import_file(self.source);client=FakeModel();result=runner(job,store.folder(job['id']),client,lambda:store.put(job),lambda:True)
   self.assertEqual(result['status'],'paused');self.assertEqual(client.calls,[])
 def test_original_time_offsets_and_duplicate_filter(self):
  self.runner();from localclip.pipeline import overlaps
  self.assertTrue(overlaps(335,353,[{'start':330,'end':350}]))
  self.assertFalse(overlaps(350,368,[{'start':330,'end':350}]))

 def test_target_limit_does_not_claim_all_candidates_scanned(self):
  runner=self.runner()
  class TwoCandidates(FakeModel):
   def review(self,prompt,**kwargs):
    result=super().review(prompt,**kwargs)
    if '以下为直播完整转写' in prompt:result['clips']*=2
    return result
  with tempfile.TemporaryDirectory() as d:
   store=Store(Path(d)/'jobs');job=store.import_file(self.source);job['options']={'max_clips':1,'candidates_per_chunk':4}
   result=runner(job,store.folder(job['id']),TwoCandidates(),lambda:store.put(job),lambda:False)
   self.assertEqual(len(result['clips']),1);self.assertFalse(result['scan_complete'])

 def test_long_video_maps_second_chunk_back_to_original_timeline(self):
  runner=self.runner()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);source=make_video(root/'long.mp4',380);store=Store(root/'jobs');job=store.import_file(source)
   result=runner(job,store.folder(job['id']),FakeModel(),lambda:store.put(job),lambda:False)
   self.assertEqual(result['status'],'complete');self.assertEqual(len(result['clips']),2)
   second=result['clips'][1];self.assertEqual(second['window'],1);self.assertGreaterEqual(second['start'],330);self.assertLessEqual(second['end'],380)
   self.assertTrue(result['scan_complete'])
 def test_later_failure_preserves_exported_clip_and_partial_zip(self):
  runner=self.runner()
  class FailLater(FakeModel):
   def __init__(self):super().__init__();self.asr_count=0
   def review(self,prompt,**kwargs):
    if 'automatic speech recognition' in prompt:
     self.asr_count+=1
     if self.asr_count>1:raise RuntimeError('模拟后段失败')
    return super().review(prompt,**kwargs)
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);source=make_video(root/'long.mp4',380);store=Store(root/'jobs');job=store.import_file(source)
   result=runner(job,store.folder(job['id']),FailLater(),lambda:store.put(job),lambda:False)
   self.assertEqual(result['status'],'partial_failed');self.assertEqual(len(result['clips']),1);self.assertEqual(result['bundle'],'clips.zip')
   with zipfile.ZipFile(store.folder(job['id'])/'clips.zip') as z:self.assertEqual(json.loads(z.read('manifest.json'))['status'],'partial_failed')
