import importlib.util, tempfile, unittest
from pathlib import Path

class EditorTests(unittest.TestCase):
 def module(self):
  self.assertIsNotNone(importlib.util.find_spec('localclip.editor'),'visible editor controller required')
  from localclip import editor
  return editor
 def test_plan_rejects_bad_ranges_and_retains_source_identity(self):
  m=self.module()
  job={'id':'a'*32,'name':'demo','duration':50,'source_sha256':'hash','clips':[{'start':2.5,'end':15,'sha256':'clip'}]}
  p=m.make_plan(job)
  self.assertEqual(p['source_sha256'],'hash');self.assertEqual(p['clips'][0]['start'],2.5)
  job['clips'][0]['end']=80
  with self.assertRaises(ValueError):m.make_plan(job)
 def test_pause_takeover_and_unknown_are_durable_and_no_auto_resume(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   s=m.EditorSession(Path(d)/'state.json')
   s.prepare({'id':'x','steps':[{'op':'one'},{'op':'two'}]})
   s.pause();self.assertFalse(s.next_action());s.takeover();self.assertEqual(s.snapshot()['status'],'manual')
   with self.assertRaises(ValueError):s.resume(verified=False)
   s.resume(verified=True);a=s.next_action();self.assertEqual(a['op'],'one')
   s2=m.EditorSession(Path(d)/'state.json');self.assertEqual(s2.snapshot()['status'],'uncertain')
   with self.assertRaises(ValueError):s2.resume(verified=True)
 def test_pause_after_intent_prevents_input_and_confirm_does_not_resume(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   s=m.EditorSession(Path(d)/'state.json');s.prepare({'id':'x','steps':[{'op':'one'},{'op':'two'}]});s.resume(verified=True)
   a=s.next_action();s.pause();self.assertFalse(s.input_allowed(a['ticket']))
   s.confirm(a['ticket'],{'ok':True});self.assertEqual(s.snapshot()['status'],'paused');self.assertEqual(s.snapshot()['cursor'],1)
 def test_failed_readback_blocks_without_replaying(self):
  m=self.module()
  with tempfile.TemporaryDirectory() as d:
   s=m.EditorSession(Path(d)/'state.json');s.prepare({'id':'x','steps':[{'op':'one'}]});s.resume(verified=True)
   a=s.next_action();s.confirm(a['ticket'],{'ok':False,'reason':'cannot confirm'})
   self.assertEqual(s.snapshot()['status'],'uncertain');self.assertFalse(s.next_action())
 def test_observed_ocr_filename_variants_locate_same_owned_track(self):
  from localclip.mac_editor import normalized_name
  expected=normalized_name('LC_6b932a_001')
  for text in ['LC6b932a_001.mp4','LC 6b932a 001.mp4','LC_6b932a_001.mp4']:
   self.assertIn(expected,normalized_name(text))
 def test_native_new_draft_waits_for_delayed_project_readback(self):
  import json,threading,time
  from unittest.mock import patch
  from localclip.mac_editor import MacEditor
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);folder=root/'new';folder.mkdir()
   def save():time.sleep(.15);(folder/'draft_info.json').write_text('{}')
   thread=threading.Thread(target=save);thread.start()
   driver=object.__new__(MacEditor);driver.wait=time.sleep;driver.guard=lambda:None
   with patch('localclip.mac_editor.DRAFT_ROOT',root):
    self.assertEqual(driver.wait_new(set(),timeout=1),folder)
   thread.join()
 def test_live_window_check_overrules_stale_foreground_application(self):
  from types import SimpleNamespace
  from localclip.mac_editor import MacEditor,Interrupted
  m=object.__new__(MacEditor);m.allowed=lambda:True;notices=[];m.interrupt=notices.append
  m.K=SimpleNamespace(NSWorkspace=SimpleNamespace(sharedWorkspace=lambda:SimpleNamespace(frontmostApplication=lambda:SimpleNamespace(bundleIdentifier=lambda:'com.lemon.lvpro'))))
  m.app=SimpleNamespace(processIdentifier=lambda:42)
  m.Q=SimpleNamespace(kCGWindowListOptionOnScreenOnly=1,CGSessionCopyCurrentDictionary=lambda:{},CGWindowListCopyWindowInfo=lambda *_:[{'kCGWindowLayer':0,'kCGWindowOwnerPID':43,'kCGWindowBounds':{'Width':1000,'Height':800}}])
  with self.assertRaises(Interrupted):m.guard()
  self.assertTrue(notices)
