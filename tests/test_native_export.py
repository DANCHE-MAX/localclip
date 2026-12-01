import importlib.util,json,tempfile,unittest
from pathlib import Path
from helpers import make_video

class NativeExportTests(unittest.TestCase):
 def test_native_auto_filename_is_allowed_only_in_reserved_empty_folder(self):
  from localclip import native_export
  from types import SimpleNamespace
  observed=getattr(native_export,'observed_path',None);self.assertTrue(callable(observed),'Read the actual native filename within the reserved folder')
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d)/'reserved';folder.mkdir();target=folder/'draft(1).mp4'
   def driver(path):return SimpleNamespace(windows=lambda:[{'AXTitle':'导出'}],attr=lambda e,k:e.get(k),walk=lambda _:[{'AXValue':str(path)}])
   self.assertEqual(observed(driver(target),folder),target)
   with self.assertRaises(ValueError):observed(driver(Path(d)/'outside.mp4'),folder)
   target.write_bytes(b'keep')
   with self.assertRaises(ValueError):observed(driver(target),folder)
 def module(self):
  self.assertIsNotNone(importlib.util.find_spec('localclip.exports'),'Native export verification is required')
  from localclip import exports
  return exports
 def test_native_export_steps_follow_cut_verification(self):
  from localclip.editor_service import desktop_plan
  job={'id':'a'*32,'name':'demo','duration':40,'source_file':'source.mp4','source_sha256':'hash','clips':[{'start':2,'end':14,'sha256':'x'}]}
  p=desktop_plan(job,Path('/tmp/contexts'));ops=[s['op'] for s in p['steps']]
  self.assertIn('export_submit',ops);self.assertLess(ops.index('verify'),ops.index('export_submit'));self.assertLess(ops.index('export_submit'),ops.index('export_wait'))
 def test_verified_media_is_confined_and_changed_file_is_not_delivered(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);folder=m.export_folder(root,'a'*24,0);video=make_video(folder/'draft.mp4',12)
   result=m.verify_output(root,'a'*24,0,video,12,{'draft':'owned','fingerprint':'fp','source_sha256':'source'})
   self.assertEqual(result['duration'],12);self.assertEqual(m.export_file(root,'a'*24,0),video)
   video.write_bytes(b'changed')
   with self.assertRaises(ValueError):m.export_file(root,'a'*24,0)
 def test_missing_wrong_duration_and_symlink_do_not_complete(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);folder=m.export_folder(root,'b'*24,0);video=make_video(root/'outside.mp4',12)
   for candidate in (folder/'missing.mp4',video):
    with self.assertRaises((ValueError,FileNotFoundError)):m.verify_output(root,'b'*24,0,candidate,12,{})
   link=folder/'link.mp4';link.symlink_to(video)
   with self.assertRaises(ValueError):m.verify_output(root,'b'*24,0,link,12,{})
   local=make_video(folder/'wrong.mp4',12)
   with self.assertRaises(ValueError):m.verify_output(root,'b'*24,0,local,18,{})
   self.assertFalse((folder/'result.json').exists())
 def test_restart_of_submitted_export_only_observes_never_resubmits(self):
  from localclip.editor import EditorSession
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'state.json';s=EditorSession(p);s.prepare({'id':'a'*24,'steps':[{'op':'export_submit'},{'op':'export_wait'}]});s.resume(verified=True);s.next_action()
   recovered=EditorSession(p);self.assertEqual(recovered.snapshot()['status'],'paused');self.assertEqual(recovered.snapshot()['cursor'],1)
   recovered.resume(verified=True);self.assertEqual(recovered.next_action()['op'],'export_wait')
 def test_export_pause_confirmation_does_not_resume(self):
  from localclip.editor import EditorSession
  with tempfile.TemporaryDirectory() as d:
   s=EditorSession(Path(d)/'s.json');s.prepare({'id':'a'*24,'steps':[{'op':'export_submit'},{'op':'export_wait'}]});s.resume(verified=True);a=s.next_action();s.takeover();s.confirm(a['ticket'],{'ok':True,'runtime':{'export_submitted':True}})
   self.assertEqual(s.snapshot()['status'],'manual');self.assertFalse(s.next_action());s.resume(verified=True);self.assertEqual(s.next_action()['op'],'export_wait')
 def test_restart_while_observing_export_remains_resumable(self):
  from localclip.editor import EditorSession
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'s.json';s=EditorSession(p);s.prepare({'id':'a'*24,'steps':[{'op':'export_wait'}]});s.resume(verified=True);s.next_action()
   recovered=EditorSession(p);self.assertEqual(recovered.snapshot()['status'],'paused');recovered.resume(verified=True);self.assertEqual(recovered.next_action()['op'],'export_wait')
 def test_export_receipt_and_step_confirmation_are_one_checkpoint(self):
  from localclip.editor import EditorSession
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'s.json';s=EditorSession(p);s.prepare({'id':'a'*24,'steps':[{'op':'export_wait'},{'op':'export_close'}]});s.resume(verified=True);a=s.next_action()
   receipt={'plan_id':'a'*24,'clip':0,'sha256':'verified'};s.confirm(a['ticket'],{'ok':True,'export':receipt})
   recovered=EditorSession(p);self.assertEqual(recovered.snapshot().get('completed_exports'),[receipt]);self.assertEqual(recovered.snapshot()['cursor'],1)
 def test_late_starting_video_is_not_complete_av_coverage(self):
  m=self.module()
  from localclip.media import ffmpeg
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);folder=m.export_folder(root,'a'*24,0);target=folder/'late.mp4'
   ffmpeg(['-v','error','-f','lavfi','-i','color=s=160x288:r=30:d=1','-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration=12','-filter_complex','[0:v]setpts=PTS+11/TB[v]','-map','[v]','-map','1:a','-fps_mode','passthrough','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',target])
   with self.assertRaises(ValueError):m.verify_output(root,'a'*24,0,target,12,{})
   self.assertFalse((folder/'result.json').exists())
 def test_late_audio_and_middle_video_gap_are_rejected(self):
  m=self.module()
  from localclip.media import ffmpeg
  cases=[('late_audio','1','[1:a]asetpts=PTS+11/TB[a]',['-map','0:v','-map','[a]']),('video_gap','12',"[0:v]select='lt(t,3)+gte(t,9)'[v]",['-map','[v]','-map','1:a'])]
  for name,audio_duration,filters,mapping in cases:
   with self.subTest(name=name),tempfile.TemporaryDirectory() as d:
    root=Path(d);folder=m.export_folder(root,'c'*24,0);target=folder/(name+'.mp4')
    ffmpeg(['-v','error','-f','lavfi','-i','color=s=160x288:r=30:d=12','-f','lavfi','-i','sine=frequency=440:sample_rate=16000:duration='+audio_duration,'-filter_complex',filters,*mapping,'-fps_mode','passthrough','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',target])
    with self.assertRaises(ValueError):m.verify_output(root,'c'*24,0,target,12,{})
