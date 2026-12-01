"""Launch the standalone local browser app."""
import argparse,hashlib,json,sys,webbrowser,urllib.request
from pathlib import Path
from .server import make_server

def main():
 p=argparse.ArgumentParser(description='本地视频自动剪辑：导入、筛选、预览和导出')
 p.add_argument('--port',type=int,default=8769);p.add_argument('--data',type=Path,default=Path(__file__).resolve().parents[1]/'data');p.add_argument('--no-browser',action='store_true');args=p.parse_args()
 if not 0<=args.port<=65535:p.error('端口范围为 0–65535')
 try:server=make_server(args.data,args.port)
 except (OSError,RuntimeError) as error:
  url=f'http://127.0.0.1:{args.port}'
  try:
   with urllib.request.urlopen(url+'/api/health',timeout=1) as response:health=json.load(response)
   expected=hashlib.sha256(str(args.data.resolve()).encode()).hexdigest()[:20]
   if health.get('app')=='localclip' and health.get('project_id')==expected:
    print('本项目已在运行：'+url,flush=True)
    if not args.no_browser:webbrowser.open(url)
    return 0
  except Exception:pass
  print('启动未完成：'+str(error),file=sys.stderr);return 1
 url=f'http://127.0.0.1:{server.server_port}';print('本地视频自动剪辑已启动：'+url,flush=True)
 if not args.no_browser:webbrowser.open(url)
 try:server.serve_forever()
 except KeyboardInterrupt:print('\n正在保留任务并退出。',flush=True)
 finally:server.editor.close();server.server_close();server.manager.close()
 return 0

if __name__=='__main__':raise SystemExit(main())
