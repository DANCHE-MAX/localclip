"""macOS Jianying 5.5 GUI adapter; local Accessibility, Quartz and project readback.
Only creates new drafts. Never writes editor project JSON or changes user shortcuts.
"""
import hashlib,json,os,platform,threading,time
from pathlib import Path

BUNDLE='com.lemon.lvpro'
MAGIC=0x4C434C4950
DRAFT_ROOT=Path.home()/'Movies/JianyingPro/User Data/Projects/com.lveditor.draft'

def normalized_name(value):return ''.join(c for c in str(value) if c.isalnum()).casefold()

class Interrupted(Exception):pass

class MacEditor:
 def __init__(self,allowed=lambda:True,interrupt=lambda reason:None):
  if platform.system()!='Darwin':raise ValueError('剪映可视化执行目前支持 macOS')
  try:
   import AppKit as K,Quartz as Q,ApplicationServices as A
  except ImportError:raise ValueError('请安装 requirements-mac.txt 中的桌面依赖') from None
  self.K,self.Q,self.A=K,Q,A;self.allowed=allowed;self.interrupt=interrupt;self.tap=None;self.loop=None;self.app=None;self.thread=None;self.armed=False;self.inputs=0
 def attr(self,e,k):
  err,value=self.A.AXUIElementCopyAttributeValue(e,k,None);return value if err==0 else None
 def children(self,e):return self.attr(e,'AXChildren') or []
 def walk(self,e,depth=0):
  yield e
  if depth<12:
   for c in self.children(e):yield from self.walk(c,depth+1)
 def find(self,key,value,root=None,contains=False):
  found=[e for e in self.walk(root or self.root()) if (value in str(self.attr(e,key) or '') if contains else self.attr(e,key)==value)]
  if len(found)!=1:raise ValueError('无法唯一识别剪映控件：'+value)
  return found[0]
 def wait_find(self,key,value,timeout=3):
  end=time.monotonic()+timeout
  while time.monotonic()<end:
   self.guard()
   try:return self.find(key,value)
   except ValueError:self.wait(.08)
  raise ValueError('剪映界面尚未就绪：'+value)
 def root(self):
  apps=self.K.NSRunningApplication.runningApplicationsWithBundleIdentifier_(BUNDLE)
  if not apps:raise ValueError('请先打开剪映专业版并回到首页')
  self.app=apps[0];return self.A.AXUIElementCreateApplication(self.app.processIdentifier())
 def probe(self):
  url=self.K.NSWorkspace.sharedWorkspace().URLForApplicationWithBundleIdentifier_(BUNDLE)
  if not url:return {'ready':False,'message':'未安装剪映专业版，请从官网安装','official_url':'https://www.jianying.com/web/professional'}
  bundle=self.K.NSBundle.bundleWithURL_(url);version=str(bundle.objectForInfoDictionaryKey_('CFBundleShortVersionString'))
  ax=bool(self.A.AXIsProcessTrusted());screen=bool(self.Q.CGPreflightScreenCaptureAccess())
  ready=version=='5.5.0' and ax and screen
  return {'ready':ready,'version':version,'accessibility':ax,'screen_capture':screen,'message':('剪映可视化环境已就绪' if ready else ('当前适配剪映 5.5.0；此版本需适配后才能执行' if version!='5.5.0' else '需要本项目 Python 的辅助功能和屏幕录制权限；请在系统设置手动授权'))}
 def windows(self):return self.attr(self.root(),'AXWindows') or []
 def window(self):
  windows=[w for w in self.windows() if self.attr(w,'AXTitle')=='剪映专业版']
  if len(windows)!=1:raise ValueError('请关闭剪映弹窗并回到首页或当前专用草稿')
  return windows[0]
 def home(self):
  return any('HomePageStartProjectDesp' in str(self.attr(e,'AXDescription') or '') for e in self.walk(self.window()))
 def front_window_pid(self):
  windows=self.Q.CGWindowListCopyWindowInfo(self.Q.kCGWindowListOptionOnScreenOnly,0)
  for w in windows:
   b=w.get('kCGWindowBounds',{})
   if w.get('kCGWindowLayer')==0 and b.get('Width',0)>100 and b.get('Height',0)>50 and w.get('kCGWindowAlpha',1)>0:return w.get('kCGWindowOwnerPID')
  return None
 def guard(self):
  if not self.allowed():raise Interrupted('已停止桌面输入')
  session=self.Q.CGSessionCopyCurrentDictionary() or {}
  if session.get('CGSSessionScreenIsLocked') or session.get('kCGSSessionOnConsoleKey') is False:self.interrupt('Mac 当前不可进行可视化操作，请解锁后明确继续');raise Interrupted('桌面不可操作')
  if not self.app or self.front_window_pid()!=self.app.processIdentifier():self.interrupt('实际前台窗口已改变，已停止自动化');raise Interrupted('实际窗口失去前台')
  front=self.K.NSWorkspace.sharedWorkspace().frontmostApplication()
  if not front or front.bundleIdentifier()!=BUNDLE:self.interrupt('剪映失去前台，已交给人工');raise Interrupted('剪映失去前台')
 def wait(self,seconds):
  end=time.monotonic()+seconds
  while time.monotonic()<end:self.guard();time.sleep(min(.04,max(0,end-time.monotonic())))
 def _post(self,event):
  self.inputs+=1
  self.Q.CGEventSetIntegerValueField(event,self.Q.kCGEventSourceUserData,MAGIC)
  self.Q.CGEventPost(self.Q.kCGHIDEventTap,event)
 def key(self,code,flags=0):
  self.guard();Q=self.Q
  try:
   event=Q.CGEventCreateKeyboardEvent(None,code,True);Q.CGEventSetFlags(event,flags);self._post(event)
  finally:
   event=Q.CGEventCreateKeyboardEvent(None,code,False);Q.CGEventSetFlags(event,flags);self._post(event)
  self.wait(.035)
 def text(self,text):
  self.guard();Q=self.Q
  for down in (True,False):
   e=Q.CGEventCreateKeyboardEvent(None,0,down);Q.CGEventKeyboardSetUnicodeString(e,len(text.encode('utf-16-le'))//2,text);self._post(e)
  self.wait(.1)
 def click(self,x,y):
  self.guard();Q=self.Q
  try:
   event=Q.CGEventCreateMouseEvent(None,Q.kCGEventLeftMouseDown,(x,y),0);Q.CGEventSetFlags(event,0);self._post(event);self.wait(.15)
  finally:
   event=Q.CGEventCreateMouseEvent(None,Q.kCGEventLeftMouseUp,(x,y),0);Q.CGEventSetFlags(event,0);self._post(event)
  self.wait(.12)
 def point(self,e):
  _,p=self.A.AXValueGetValue(self.attr(e,'AXPosition'),self.A.kAXValueCGPointType,None)
  _,s=self.A.AXValueGetValue(self.attr(e,'AXSize'),self.A.kAXValueCGSizeType,None)
  return float(p.x),float(p.y),float(s.width),float(s.height)
 def press(self,e):
  self.guard()
  if self.attr(e,'AXEnabled') is False:raise ValueError('剪映命令当前不可用')
  err=self.A.AXUIElementPerformAction(e,'AXPress')
  if err:
   x,y,w,h=self.point(e);self.click(x+w/2,y+h/2)
  self.wait(.15)
 def menu(self,title):self.press(self.find('AXTitle',title))
 def activate(self):
  import subprocess
  subprocess.run(['open','-b',BUNDLE],check=True,timeout=5);end=time.monotonic()+5;stable=None
  while time.monotonic()<end:
   if not self.allowed():raise Interrupted('已停止切换剪映')
   try:self.root()
   except ValueError:time.sleep(.05);continue
   if self.front_window_pid()==self.app.processIdentifier():
    stable=stable or time.monotonic()
    if time.monotonic()-stable>=.3:return
   else:stable=None
   time.sleep(.05)
  raise ValueError('剪映未能保持在实际前台，请切回剪映后明确继续')
 def arm(self):
  import subprocess,sys
  ready=threading.Event();self.watch_ready=False;self.disarming=False
  self.watcher=subprocess.Popen([sys.executable,'-B',str(Path(__file__).with_name('native_watch.py'))],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1)
  def read():
   for line in self.watcher.stdout:
    tag=line.strip()
    if tag=='ready':self.watch_ready=True;ready.set()
    elif tag=='manual':self.interrupt('检测到人工键鼠操作，已停止自动化')
    elif tag in ('blocked','unavailable'):self.interrupt('桌面监听已中断，等待人工接管');ready.set()
   if not self.disarming:self.interrupt('桌面监听已退出，等待人工接管')
  self.thread=threading.Thread(target=read,daemon=True);self.thread.start()
  if not ready.wait(4) or not self.watch_ready:
   self.disarm();raise ValueError('无法监听暂停与人工输入；未开始自动操作')
 def disarm(self):
  self.disarming=True;watcher=getattr(self,'watcher',None)
  if watcher:
   if watcher.poll() is None:
    watcher.terminate()
    try:watcher.wait(timeout=2)
    except Exception:watcher.kill();watcher.wait()
   if self.thread:self.thread.join(timeout=1)
   if watcher.stdout:watcher.stdout.close()
  self.watcher=None;self.thread=None
 def playhead(self):
  import re
  e=self.find('AXDescription','currentProgress|',root=self.window(),contains=True);m=re.search(r'currentProgress\|(\d+):(\d+):(\d+):(\d+)',str(self.attr(e,'AXDescription')))
  if not m:raise ValueError('无法读取剪映播放头时间')
  h,n,s,f=map(int,m.groups());return h*3600+n*60+s+f/30
 def ruler(self):
  e=self.find('AXDescription','TimeLineRulerAdsorb',root=self.window());x,y,w,h=self.point(e);return x+w/2,y+h/2
 def seek(self,target):
  # Local contexts are <=34 seconds, allowing a non-mutating ruler calibration.
  self.key(115);self.wait(.1)
  if abs(self.playhead())>1/60:raise ValueError('无法确认时间线起点')
  x0,y=self.ruler()
  for _ in range(30):self.key(124)
  x1,_=self.ruler();t=self.playhead();scale=(x1-x0)/t if t else 0
  if scale<2:raise ValueError('时间线缩放不足，请放大后继续')
  x=x0+target*scale;wx,wy,ww,wh=self.point(self.window())
  if not wx+130<x<wx+ww-20:raise ValueError('剪点不在当前可视时间线内，请核对缩放')
  self.click(x,y)
  expected=round(target*30)
  for _ in range(90):
   actual=round(self.playhead()*30)
   if actual==expected:return
   self.key(124 if actual<expected else 123)
  raise ValueError('播放头精确定位未确认，未发送分割')
 def read(self,folder):
  folder=Path(folder).resolve()
  if folder.parent!=DRAFT_ROOT.resolve():raise ValueError('工程不在已知剪映草稿目录')
  path=folder/'draft_info.json'
  if path.is_symlink():raise ValueError('工程路径异常')
  x=json.loads(path.read_text());return x
 def imported(self,folder):
  x=json.loads((Path(folder)/'draft_meta_info.json').read_text())
  return [str(Path(m['file_Path']).resolve()) for g in x.get('draft_materials',[]) for m in g.get('value',[]) if m.get('metetype')=='video' and m.get('file_Path')]
 def fingerprint(self,folder):
  x=self.read(folder);payload={k:x.get(k) for k in ('id','fps','tracks','materials','canvas_config','keyframes','time_marks')}
  return hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 def segments(self,folder):
  x=self.read(folder);videos={m['id']:m for m in x.get('materials',{}).get('videos',[])};out=[]
  for t in x.get('tracks',[]):
   if t.get('type')!='video':raise ValueError('检测到人工添加的轨道，自动化保持停止')
   for s in t.get('segments',[]):
    out.append({'source':videos.get(s.get('material_id'),{}).get('path'),'start':s.get('source_timerange',{}).get('start',0)/1e6,'duration':s.get('source_timerange',{}).get('duration',0)/1e6,'target':s.get('target_timerange',{}).get('start',0)/1e6})
  return out
 def screenshot(self,path):
  im,_=self.image();Q=self.Q
  url=self.K.NSURL.fileURLWithPath_(str(Path(path).resolve()));dest=Q.CGImageDestinationCreateWithURL(url,'public.png',1,None)
  if not dest:raise ValueError('无法保存剪映窗口画面')
  Q.CGImageDestinationAddImage(dest,im,None)
  if not Q.CGImageDestinationFinalize(dest):raise ValueError('剪映窗口画面保存未完成')
 def image(self,window_title='剪映专业版'):
  # Use macOS's window-scoped capture utility. The legacy CG capture can
  # return nil despite valid permission on newer macOS, including on resume.
  import subprocess,tempfile
  Q=self.Q
  if not Q.CGPreflightScreenCaptureAccess():raise ValueError('尚未允许屏幕读取，请在系统设置手动授权')
  self.root();windows=Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly,0)
  w=next((w for w in windows if w.get('kCGWindowOwnerPID')==self.app.processIdentifier() and w.get('kCGWindowName')==window_title),None)
  if not w:raise ValueError('无法读取剪映窗口，请确认窗口未最小化')
  with tempfile.TemporaryDirectory(prefix='localclip-window-') as folder:
   target=Path(folder)/'window.png'
   try:result=subprocess.run(['/usr/sbin/screencapture','-x','-o',f'-l{int(w["kCGWindowNumber"])}',str(target)],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=4)
   except (OSError,subprocess.TimeoutExpired):raise ValueError('剪映窗口读取未完成，已停止自动化') from None
   if result.returncode or not target.is_file() or not target.stat().st_size:raise ValueError('无法读取剪映窗口画面，已停止自动化')
   source=Q.CGImageSourceCreateWithData(target.read_bytes(),None);im=Q.CGImageSourceCreateImageAtIndex(source,0,None) if source else None
   if im is None:raise ValueError('剪映窗口图像无效，已停止自动化')
  return im,w['kCGWindowBounds']
 def texts(self,header_only=False,region=None,window_title='剪映专业版'):
  import Vision
  im,bounds=self.image(window_title) if window_title!='剪映专业版' else self.image()
  if header_only:
   bounds=dict(bounds);scale=self.Q.CGImageGetWidth(im)/bounds['Width'];offset=bounds['Width']*.3
   im=self.Q.CGImageCreateWithImageInRect(im,self.Q.CGRectMake(offset*scale,0,bounds['Width']*.4*scale,38*scale))
   bounds.update(X=bounds['X']+offset,Width=bounds['Width']*.4,Height=38)
  if region:
   bounds=dict(bounds);x,y,w,h=region;scale=self.Q.CGImageGetWidth(im)/bounds['Width']
   im=self.Q.CGImageCreateWithImageInRect(im,self.Q.CGRectMake((x-bounds['X'])*scale,(y-bounds['Y'])*scale,w*scale,h*scale));bounds.update(X=x,Y=y,Width=w,Height=h)
  request=Vision.VNRecognizeTextRequest.alloc().init();request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate);request.setRecognitionLanguages_(['zh-Hans','en-US']);request.setUsesLanguageCorrection_(False)
  handler=Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(im,{})
  ok,error=handler.performRequests_error_([request],None)
  if not ok:raise ValueError('剪映画面文字识别未完成')
  out=[]
  for r in request.results() or []:
   c=r.topCandidates_(1)[0];b=r.boundingBox();out.append({'text':str(c.string()),'confidence':float(c.confidence()),'x':float(bounds['X']+b.origin.x*bounds['Width']),'y':float(bounds['Y']+(1-b.origin.y-b.size.height)*bounds['Height']),'w':float(b.size.width*bounds['Width']),'h':float(b.size.height*bounds['Height'])})
  return out
 def assert_project(self,runtime):
  if not runtime.get('draft'):raise ValueError('还未绑定专用新草稿')
  if runtime.get('window_bounds') and list(self.point(self.window()))!=list(runtime['window_bounds']):raise ValueError('剪映窗口布局已改变，请保留工程并结束自动化后重新准备')
  if runtime.get('timeline_bounds') and list(self.point(self.find('AXDescription','MainTimeLineRoot',root=self.window())))!=list(runtime['timeline_bounds']):raise ValueError('时间线布局已改变，未继续输入')
  name=Path(runtime['draft']).name;_,wy,ww,_=self.point(self.window())
  normalize=normalized_name
  if sum(normalize(p.name)==normalize(name) for p in DRAFT_ROOT.iterdir() if p.is_dir())!=1:raise ValueError('草稿名称识别存在歧义')
  visible=self.texts(header_only=True)
  if not any(normalize(t['text'])==normalize(name) for t in visible):raise ValueError('当前剪映草稿身份未确认，请回到本次专用草稿')
  imports=self.imported(runtime['draft'])
  if len(imports)>1 or any(p!=runtime.get('context') for p in imports):raise ValueError('工程中出现其他素材，已停止自动化')
  if runtime.get('fingerprint') and self.fingerprint(runtime['draft'])!=runtime['fingerprint']:raise ValueError('检测到工程内容变化；保留人工修改，未继续自动裁切')
 def export_header(self,runtime):
  name=Path(runtime['draft']).name
  if sum(normalized_name(p.name)==normalized_name(name) for p in DRAFT_ROOT.iterdir() if p.is_dir())!=1:raise ValueError('导出草稿名称存在歧义')
  if not any(normalized_name(t['text'])==normalized_name(name) for t in self.texts(header_only=True)):raise ValueError('当前草稿不是本次专用工程，未导出')
 def assert_export_owner(self,runtime):
  if not runtime.get('draft'):raise ValueError('尚未绑定本次导出草稿')
  self.read(runtime['draft'])
  if runtime.get('fingerprint') and self.fingerprint(runtime['draft'])!=runtime['fingerprint']:raise ValueError('草稿内容在导出期间变化，已停止；保留人工修改')
 def bind_export(self,runtime):
  import copy
  r=copy.deepcopy(runtime);self.export_header(r);self.read(r['draft'])
  actual=self.fingerprint(r['draft']);r['human_edits']=actual!=r.get('fingerprint');r['fingerprint']=actual;r['export_bound']=True
  return r
 def add_source(self):
  # 5.5 exposes the thumbnail's native plus button only on hover.
  # Its position is anchored to the observed media collection, not the screen.
  self.guard();Q=self.Q
  collect=self.find('AXDescription','VECollectTitleView:',root=self.window());x,y,w,h=self.point(collect)
  if w<150:raise ValueError('素材区布局未确认，未添加时间线')
  point=(x+107,y+67)
  event=Q.CGEventCreateMouseEvent(None,Q.kCGEventMouseMoved,point,0);Q.CGEventSetFlags(event,0);self._post(event);self.wait(.15)
  self.click(*point)
 def wait_segments(self,folder,expected):
  end=time.monotonic()+5
  while time.monotonic()<end:
   self.guard()
   try:
    actual=self.segments(folder)
    if len(actual)==len(expected) and all(abs(a['start']-b[0])<.034 and abs(a['duration']-b[1])<.034 for a,b in zip(actual,expected)):
     return actual
   except (OSError,ValueError,KeyError):pass
   self.wait(.15)
  raise ValueError('草稿未返回预期剪点；已停止，未重复发送操作')
 def wait_new(self,before,timeout=5):
  end=time.monotonic()+timeout
  while time.monotonic()<end:
   self.guard();fresh=[p for p in DRAFT_ROOT.iterdir() if p.is_dir() and p.name not in before and (p/'draft_info.json').is_file()]
   if len(fresh)>1:raise ValueError('检测到多个新草稿，未选择工程')
   if len(fresh)==1:
    try:json.loads((fresh[0]/'draft_info.json').read_text());return fresh[0]
    except (ValueError,OSError):pass
   self.wait(.08)
  raise ValueError('新草稿尚未返回可读工程，已停止并保留现场')
 def execute(self,action,runtime):
  """Each call is checkpointed by EditorSession before input. No blind retries."""
  import copy
  self.mutation_sent=False
  r=copy.deepcopy(runtime);op=action['op'];source=Path(action['context']).resolve()
  from .storage import digest
  if action.get('context_sha256') and digest(source)!=action['context_sha256']:raise ValueError('本次剪映素材已改变，未继续输入')
  if op.startswith('export_'):
   from .native_export import execute_export
   return execute_export(self,action,r)
  start=action['start'];end=action['end'];duration=action['duration']
  if op=='new':
   if r.get('draft'):self.assert_project(r)
   elif not self.home():raise ValueError('请先回到剪映首页，避免操作已有草稿')
   before={p.name for p in DRAFT_ROOT.iterdir() if p.is_dir()};self.mutation_sent=True;self.menu('新建草稿')
   fresh=self.wait_new(before)
   r={'draft':str(fresh),'context':str(source),'fingerprint':self.fingerprint(fresh),'window_bounds':self.point(self.window()),'timeline_bounds':self.point(self.find('AXDescription','MainTimeLineRoot',root=self.window()))}
   if self.segments(r['draft']):raise ValueError('新草稿不是空白工程')
  else:
   self.assert_project(r)
   if op in ('import_open','path_dialog','path_fill','path_go','import_confirm') and self.imported(r['draft'])==[str(source)]:return {'ok':True,'runtime':r,'draft':r['draft']}
   if op=='import_open':
    try:self.find('AXIdentifier','open-panel')
    except ValueError:self.menu('导入')
   elif op=='path_dialog':
    self.wait_find('AXIdentifier','open-panel')
    try:self.find('AXIdentifier','PathTextField')
    except ValueError:self.key(5,self.Q.kCGEventFlagMaskCommand|self.Q.kCGEventFlagMaskShift)
   elif op=='path_fill':
    field=self.wait_find('AXIdentifier','PathTextField');self.guard();error=self.A.AXUIElementSetAttributeValue(field,'AXValue',str(source))
    if error or self.attr(field,'AXValue')!=str(source):raise ValueError('导入路径未确认')
   elif op=='path_go':
    try:field=self.find('AXIdentifier','PathTextField')
    except ValueError:self.wait_find('AXIdentifier','open-panel')
    else:
     if self.attr(field,'AXValue')!=str(source):raise ValueError('本次素材位置已改变')
     self.key(36)
   elif op=='import_confirm':
    if self.imported(r['draft'])==[str(source)]:
     r['fingerprint']=self.fingerprint(r['draft']);return {'ok':True,'runtime':r,'draft':r['draft']}
    # Confirm the selected URL rather than importing a previous file selection.
    panel=self.wait_find('AXIdentifier','open-panel');paths=[]
    for e in self.walk(panel):
     url=self.attr(e,'AXURL')
     if self.attr(e,'AXSelected') and url:paths.append(str(url.filePathURL().path()))
    if paths!=[str(source)]:raise ValueError('文件选择与本次素材不一致，未导入')
    self.mutation_sent=True;self.press(self.find('AXIdentifier','OKButton'));self.wait(.5)
    deadline=time.monotonic()+5
    while self.imported(r['draft'])!=[str(source)] and time.monotonic()<deadline:self.wait(.1)
    if self.imported(r['draft'])!=[str(source)]:raise ValueError('导入素材回执未确认')
   elif op=='add':
    videos=self.read(r['draft']).get('materials',{}).get('videos',[])
    if self.segments(r['draft']) or self.imported(r['draft'])!=[str(source)]:raise ValueError('空白草稿或导入素材未确认')
    self.mutation_sent=True;self.add_source();self.wait_segments(r['draft'],[(0,duration)])
    _,ry,_,_=self.point(self.find('AXDescription','MainTimeLineRoot',root=self.window()))
    wx,wy,ww,wh=self.point(self.window())
    labels=[t for t in self.texts(region=(wx+130,ry+45,min(800,ww-150),wh-(ry-wy)-50)) if t['y']>ry+40 and normalized_name(source.stem) in normalized_name(t['text'])]
    if not labels:raise ValueError('无法定位本次素材轨道，未开始分割')
    r['track_y']=min(labels,key=lambda t:t['y'])['y']+28
   elif op=='seek_end':self.seek(end)
   elif op=='seek_start':self.seek(start)
   elif op in ('split_end','split_start'):
    target=end if op=='split_end' else start
    if abs(self.playhead()-round(target*30)/30)>.017:raise ValueError('播放头与剪点不一致，未分割')
    x,_=self.ruler();self.click(x,r['track_y'])
    if abs(self.playhead()-round(target*30)/30)>.017:raise ValueError('选择轨道后播放头未确认')
    self.mutation_sent=True;self.menu('分割')
    expected=[(0,end),(end,duration-end)] if op=='split_end' else [(0,start),(start,end-start)]
    self.wait_segments(r['draft'],expected)
   elif op in ('delete_tail','delete_head'):
    # Calibrate a point inside the disposable side; then use the native menu.
    target=(end+duration)/2 if op=='delete_tail' else start/2
    self.seek(target);x,_=self.ruler();self.click(x,r['track_y']);self.mutation_sent=True;self.menu('删除')
    expected=[(0,end)] if op=='delete_tail' else [(start,end-start)]
    self.wait_segments(r['draft'],expected)
   elif op=='verify':
    actual=self.wait_segments(r['draft'],[(start,end-start)])
    if Path(actual[0]['source']).resolve()!=source or actual[0]['target']>.034:raise ValueError('最终片段来源或时间线起点未确认')
   else:raise ValueError('未知剪映操作')
  r['fingerprint']=self.fingerprint(r['draft'])
  return {'ok':True,'runtime':r,'draft':r['draft']}
