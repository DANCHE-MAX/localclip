import subprocess,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from localclip.mac_editor import MacEditor

class NativeCaptureTests(unittest.TestCase):
 def adapter(self,permission=True):
  m=object.__new__(MacEditor);m.root=lambda:None;m.app=SimpleNamespace(processIdentifier=lambda:42)
  m.Q=SimpleNamespace(kCGWindowListOptionOnScreenOnly=1,kCGWindowListOptionIncludingWindow=8,kCGWindowImageBoundsIgnoreFraming=1,CGRectNull=None,
   CGPreflightScreenCaptureAccess=lambda:permission,CGWindowListCopyWindowInfo=lambda *_:[{'kCGWindowOwnerPID':42,'kCGWindowName':'剪映专业版','kCGWindowNumber':7,'kCGWindowBounds':{'X':0,'Y':30,'Width':3440,'Height':1320}}],CGWindowListCreateImage=lambda *_:None,
   CGImageSourceCreateWithData=lambda data,options:data,CGImageSourceCreateImageAtIndex=lambda data,index,options:'decoded-png' if data.startswith(b'\x89PNG\r\n\x1a\n') else None)
  m.K=SimpleNamespace(NSURL=SimpleNamespace(fileURLWithPath_=lambda p:p));return m
 def test_valid_permission_and_nil_legacy_capture_use_exact_native_window(self):
  m=self.adapter();calls=[]
  def capture(args,**kwargs):calls.append(args);Path(args[-1]).write_bytes(b'\x89PNG\r\n\x1a\ntest');return subprocess.CompletedProcess(args,0)
  with patch('subprocess.run',side_effect=capture):
   try:im,bounds=m.image()
   except ValueError as e:self.fail('Legacy nil must not prevent native window capture: '+str(e))
  self.assertEqual(im,'decoded-png');self.assertEqual(bounds['Width'],3440);self.assertIn('-l7',calls[0]);self.assertNotIn('-R',calls[0]);self.assertNotIn('-c',calls[0])
 def test_denied_permission_or_failed_capture_stays_blocked(self):
  m=self.adapter(False)
  with patch('subprocess.run') as run,self.assertRaises(ValueError):m.image()
  run.assert_not_called()
  m=self.adapter()
  with patch('subprocess.run',return_value=subprocess.CompletedProcess([],1)),self.assertRaises(ValueError):m.image()
  with patch('subprocess.run',side_effect=subprocess.TimeoutExpired('capture',4)),self.assertRaises(ValueError):m.image()
