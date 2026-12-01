import importlib,importlib.util,json,tempfile,threading,time,unittest,urllib.request,urllib.error
from pathlib import Path
from helpers import make_video,FakeModel

class ServerTests(unittest.TestCase):
 def app(self,root):
  self.assertIsNotNone(importlib.util.find_spec('localclip.server'),'Local web server required')
  module=importlib.import_module('localclip.server');server=module.make_server(root,port=0,client_factory=lambda *_:FakeModel());thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();self.addCleanup(lambda:(server.shutdown(),server.server_close(),server.manager.close()))
  return server
 def request(self,base,path,data=None,token=None,origin=None,headers=None):
  h=headers or {}
  if token:h['X-Localclip-Token']=token
  if origin:h['Origin']=origin
  req=urllib.request.Request(base+path,data=data,headers=h)
  return urllib.request.urlopen(req,timeout=10)
 def test_import_run_preview_range_and_export_without_external_network(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);source=make_video(root/'demo.mp4');server=self.app(root/'data');base=f'http://127.0.0.1:{server.server_port}'
   token=json.load(self.request(base,'/api/bootstrap'))['token']
   job=json.load(self.request(base,'/api/videos?filename=demo.mp4',source.read_bytes(),token))
   self.assertEqual(job['status'],'ready');job_id=job['id']
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,f'/api/jobs/{job_id}/start',b'{}',token)
   self.assertEqual(cm.exception.code,400)
   config=json.load(self.request(base,'/api/settings',json.dumps({'api_key':'secret'}).encode(),token));self.assertTrue(config['key_configured']);self.assertNotIn('secret',json.dumps(config))
   self.request(base,f'/api/jobs/{job_id}/start',b'{"max_clips":2}',token).close()
   end=time.monotonic()+8
   while time.monotonic()<end:
    state=json.load(self.request(base,f'/api/jobs/{job_id}'))
    if state['status'] not in ('queued','running'):break
    time.sleep(.04)
   self.assertEqual(state['status'],'complete');clip=state['clips'][0]
   with self.request(base,f'/media/{job_id}/clips/{clip["file"]}',headers={'Range':'bytes=0-31'}) as response:
    self.assertEqual(response.status,206);self.assertEqual(len(response.read()),32)
   with self.request(base,f'/media/{job_id}/clips.zip') as response:self.assertEqual(response.read(2),b'PK')
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,f'/media/{job_id}/../../settings.json')
   self.assertEqual(cm.exception.code,404)
 def test_origin_and_token_checks_block_writes(self):
  with tempfile.TemporaryDirectory() as d:
   server=self.app(Path(d));base=f'http://127.0.0.1:{server.server_port}';token=json.load(self.request(base,'/api/bootstrap'))['token']
   for kwargs in ({},{'token':'bad'},{'token':token,'origin':'https://evil.example'}):
    with self.subTest(kwargs=kwargs),self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,'/api/settings',b'{"api_key":"bad"}',**kwargs)
    self.assertEqual(cm.exception.code,403)
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,'/api/bootstrap',headers={'Host':'evil.example'})
   self.assertEqual(cm.exception.code,403)
 def test_relaunch_opens_existing_instance_of_same_project_only(self):
  from unittest.mock import patch
  import contextlib,io
  from localclip.__main__ import main
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);server=self.app(root);args=['localclip','--data',str(root),'--port',str(server.server_port),'--no-browser']
   with patch('sys.argv',args),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):self.assertEqual(main(),0)
   args[2]=str(root/'other')
   with patch('sys.argv',args),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):self.assertEqual(main(),1)
 def test_editor_routes_are_local_and_do_not_run_without_approved_clips(self):
  with tempfile.TemporaryDirectory() as d:
   server=self.app(Path(d));self.addCleanup(server.editor.close);base=f'http://127.0.0.1:{server.server_port}';token=json.load(self.request(base,'/api/bootstrap'))['token']
   state=json.load(self.request(base,'/api/editor'));self.assertEqual(state['status'],'idle')
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,'/api/editor/takeover',b'{}')
   self.assertEqual(cm.exception.code,403)
   state=json.load(self.request(base,'/api/editor/takeover',b'{}',token));self.assertEqual(state['status'],'idle')
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,'/api/editor/start',b'{}',token)
   self.assertEqual(cm.exception.code,400)
 def test_verified_native_export_preview_and_download_remain_confined(self):
  from localclip.exports import export_folder,verify_output
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);server=self.app(root);self.addCleanup(server.editor.close);base=f'http://127.0.0.1:{server.server_port}'
   folder=export_folder(root/'editor/exports','a'*24,0);video=make_video(folder/'native.mp4',12);verify_output(root/'editor/exports','a'*24,0,video,12,{})
   url='/api/editor/exports/'+('a'*24)+'/0'
   with self.request(base,url,headers={'Range':'bytes=0-15'}) as r:self.assertEqual(r.status,206);self.assertEqual(len(r.read()),16)
   with self.request(base,url+'?download=1') as r:self.assertIn('attachment',r.headers['Content-Disposition'])
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,'/api/editor/export',b'{}')
   self.assertEqual(cm.exception.code,403)
   video.write_bytes(b'changed')
   with self.assertRaises(urllib.error.HTTPError) as cm:self.request(base,url)
   self.assertEqual(cm.exception.code,404)
