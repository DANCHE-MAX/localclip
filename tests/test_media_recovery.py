import tempfile,unittest,wave
from pathlib import Path
from unittest.mock import patch
from helpers import make_video
from localclip import media

class RecoveryTests(unittest.TestCase):
 def test_interrupted_audio_is_not_published_or_reused(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);target=root/'audio.wav';calls=[]
   def ffmpeg(args):
    calls.append(args);out=Path(args[-1])
    if len(calls)==1:out.write_bytes(b'partial-audio');raise RuntimeError('interrupted')
    with wave.open(str(out),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\x00\x00'*32000)
    return ''
   with patch('localclip.media.ffmpeg',side_effect=ffmpeg):
    with self.assertRaises(RuntimeError):media.audio(root/'source.mp4',target,0,2)
    self.assertFalse(target.exists());media.audio(root/'source.mp4',target,0,2)
   self.assertEqual(len(calls),2);self.assertAlmostEqual(media.probe(target)['duration'],2,delta=.01)
 def test_partial_frames_are_rebuilt_and_have_completion_manifest(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);source=make_video(root/'source.mp4');folder=root/'frames';folder.mkdir();(folder/'001.jpg').write_bytes(b'partial')
   result=media.frames(source,folder,0,12)
   self.assertGreaterEqual(len(result),11);self.assertTrue((folder/'.complete.json').is_file());self.assertNotEqual(result[0].read_bytes(),b'partial')
