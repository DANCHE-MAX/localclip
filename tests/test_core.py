import importlib,importlib.util,json,os,tempfile,unittest
from pathlib import Path

class CoreTests(unittest.TestCase):
 def module(self,name):
  self.assertIsNotNone(importlib.util.find_spec('localclip.'+name),'Independent '+name+' module required')
  return importlib.import_module('localclip.'+name)
 def test_settings_keep_secret_private_and_validate(self):
  Settings=self.module('config').Settings
  with tempfile.TemporaryDirectory() as d:
   settings=Settings(Path(d));public=settings.save({'api_key':'test-secret','model':'model-v1','endpoint':'https://example.com/v3/responses'})
   self.assertTrue(public['key_configured']);self.assertNotIn('test-secret',json.dumps(public))
   self.assertEqual(settings.load()['api_key'],'test-secret')
   self.assertEqual((Path(d)/'settings.json').stat().st_mode&0o777,0o600)
   settings.save({'api_key':'','model':'model-v2'});self.assertEqual(settings.load()['api_key'],'test-secret')
   for endpoint in ('http://evil.test/responses','https://example.com/responses?key=secret','file:///tmp/key'):
    with self.assertRaises(ValueError):settings.save({'endpoint':endpoint})
 def test_chunk_coverage_and_short_tail(self):
  plan=self.module('media').plan_chunks
  self.assertEqual(plan(25),[(0.0,25.0)])
  self.assertEqual(plan(700),[(0.0,360.0),(330.0,690.0),(660.0,700.0)])
  self.assertEqual(plan(361),[(0.0,360.0),(330.0,361.0)])
  for value in (0,9,float('nan'),True):
   with self.assertRaises(ValueError):plan(value)
 def test_non_object_json_is_rejected(self):
  decode=self.module('model').decode_json
  self.assertEqual(decode('{"a":1}'),{'a':1})
  for value in ('[]','{"a":NaN}'):
   with self.assertRaises(ValueError):decode(value)
