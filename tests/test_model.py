import importlib,importlib.util,json,tempfile,unittest
from pathlib import Path

class ModelTests(unittest.TestCase):
 def client(self,*args,**kwargs):
  self.assertIsNotNone(importlib.util.find_spec('localclip.model'),'Cached model transport required')
  return importlib.import_module('localclip.model').ModelClient(*args,**kwargs)
 def test_cached_response_reused_without_second_request(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   def transport(body):
    calls.append(body);return {'status':'completed','model':'m','output':[{'content':[{'type':'output_text','text':'{"clips":[]}'}]}],'usage':{'total_tokens':12},'id':'response-1'}
   client=self.client({'model':'m','endpoint':'https://example.com/responses','api_key':'secret'},Path(d),transport=transport)
   self.assertEqual(client.review('prompt'),{'clips':[]});self.assertEqual(client.review('prompt'),{'clips':[]})
   self.assertEqual(len(calls),1);self.assertEqual(client.usage[0]['total_tokens'],12)
   self.assertNotIn('secret',''.join(p.read_text() for p in Path(d).glob('*.json')))
 def test_unknown_request_is_not_replayed(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   def transport(body):calls.append(body);raise TimeoutError()
   client=self.client({'model':'m','endpoint':'https://example.com/responses','api_key':'secret'},Path(d),transport=transport)
   with self.assertRaises(RuntimeError):client.review('prompt')
   with self.assertRaises(RuntimeError):client.review('prompt')
   self.assertEqual(len(calls),1)
 def test_model_alias_resolved_version_is_preserved(self):
  with tempfile.TemporaryDirectory() as d:
   client=self.client({'model':'alias','endpoint':'https://example.com/responses','api_key':'secret'},Path(d),transport=lambda _: {'status':'completed','model':'alias-version','output':[{'content':[{'type':'output_text','text':'{"ok":true}'}]}]})
   self.assertEqual(client.review('x'),{'ok':True})
   receipt=json.loads(next(Path(d).glob('*.json')).read_text());self.assertEqual(receipt['returned_model'],'alias-version')
