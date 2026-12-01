"""Jianying 5.5 native export UI; never substitutes a rendered FFmpeg file."""
import copy,math,shutil,time
from pathlib import Path
from .exports import export_folder,verify_output

def dialog(m):
 wins=[w for w in m.windows() if m.attr(w,'AXTitle')=='导出']
 if len(wins)!=1:raise ValueError('剪映导出窗口未确认，请保留现场核对')
 return wins[0]

def control(m,name):
 root=dialog(m);elements=[e for e in m.walk(root) if m.attr(e,'AXDescription')==name or m.attr(e,'AXTitle')==name]
 unique={tuple(m.point(e)):e for e in elements}
 if len(unique)!=1:raise ValueError('导出控件无法唯一识别：'+name)
 return next(iter(unique.values()))

def click(m,e):
 if m.attr(e,'AXEnabled') is False:raise ValueError('导出控件当前不可用')
 x,y,w,h=m.point(e);m.click(x+w/2,y+h/2)

def check_path(m,expected):
 values=[str(m.attr(e,'AXValue') or '') for e in m.walk(dialog(m))]
 if str(expected) not in values:raise ValueError('剪映导出位置与独立成片目录不一致，未提交')

def observed_path(m,folder):
 candidates={str(m.attr(e,'AXValue')) for e in m.walk(dialog(m)) if str(m.attr(e,'AXValue') or '').lower().endswith('.mp4')}
 if len(candidates)!=1:raise ValueError('剪映实际导出文件名未唯一返回')
 path=Path(next(iter(candidates)))
 if not path.is_absolute() or path.parent.resolve()!=Path(folder).resolve() or path.is_symlink() or path.exists():raise ValueError('导出位置不在独立目录或已有文件，未覆盖或提交')
 return path

def check_settings(m):
 texts=[t['text'].replace(' ','').lower() for t in m.texts(window_title='导出')]
 if not all(any(w in t for t in texts) for w in ('1080p','h.264','mp4','30fps')):raise ValueError('导出规格尚未确认：需要 1080P、H.264、MP4、30fps')

def execute_export(m,a,r):
 m.guard();m.assert_export_owner(r);op=a['op'];r=copy.deepcopy(r)
 if op=='export_open':
  m.export_header(r)
  folder=export_folder(a['export_root'],a['plan_id'],a['clip']);path=folder/(Path(r['draft']).name+'.mp4')
  if path.exists() or path.is_symlink():raise ValueError('本次导出目标已存在，未覆盖或重复导出')
  duration=m.read(r['draft']).get('duration',0)/1e6
  if not math.isfinite(duration) or not 0<duration<=3600:raise ValueError('当前草稿导出时长无效')
  if shutil.disk_usage(folder).free<max(256*1024**2,int(duration*2*1024**2)):raise ValueError('可用空间不足以安全导出，请释放空间后明确继续')
  r.update(export_path=str(path),export_duration=duration,export_submitted=False)
  click(m,m.find('AXDescription','MainWindowTitleBarExportBtn'));dialog(m)
 elif op=='export_folder_open':
  click(m,control(m,'ExportFileNameInputBtn'));m.wait_find('AXIdentifier','open-panel')
 elif op=='export_folder_path':
  m.wait_find('AXIdentifier','open-panel')
  try:field=m.find('AXIdentifier','PathTextField')
  except ValueError:m.key(5,m.Q.kCGEventFlagMaskCommand|m.Q.kCGEventFlagMaskShift);field=m.wait_find('AXIdentifier','PathTextField')
  folder=str(Path(r['export_path']).parent);m.guard();err=m.A.AXUIElementSetAttributeValue(field,'AXValue',folder)
  if err or m.attr(field,'AXValue')!=folder:raise ValueError('独立导出目录输入未确认')
  m.key(36);m.wait(.2)
 elif op=='export_folder_confirm':
  try:panel=m.find('AXIdentifier','open-panel')
  except ValueError:dialog(m)
  else:click(m,m.find('AXIdentifier','OKButton',root=panel));m.wait(.3)
  r['export_path']=str(observed_path(m,Path(r['export_path']).parent));check_path(m,r['export_path'])
 elif op=='export_settings':
  check_path(m,r['export_path']);click(m,control(m,'ExportSharpnessInput'));choice=m.wait_find('AXDescription','1080P');click(m,choice);m.wait(.2);check_settings(m)
 elif op=='export_submit':
  if r.get('export_submitted'):raise ValueError('本次导出已提交，禁止重复发送')
  check_path(m,r['export_path']);check_settings(m)
  if Path(r['export_path']).exists():raise ValueError('导出目标已出现文件，停止避免重复覆盖')
  m.guard();m.mutation_sent=True;click(m,control(m,'ExportOkBtn'));r['export_submitted']=True
 elif op=='export_wait':
  if not r.get('export_submitted'):raise ValueError('没有已记录的导出提交，未冒充原生成片')
  target=Path(r['export_path']);deadline=time.monotonic()+240;previous=None;stable=0;last_error='剪映尚未生成成片'
  while time.monotonic()<deadline:
   m.guard();m.assert_export_owner(r)
   if target.is_file() and not target.is_symlink():
    st=target.stat();signature=(st.st_size,st.st_mtime_ns)
    stable=stable+1 if signature==previous else 0;previous=signature
    if stable>=2:
     try:
      result=verify_output(a['export_root'],a['plan_id'],a['clip'],target,r['export_duration'],{'draft':r['draft'],'fingerprint':r['fingerprint'],'source_sha256':a['source_sha256'],'original_start':a['original_start'],'original_end':a['original_end'],'human_edits':r.get('human_edits',False)})
     except (ValueError,OSError) as e:last_error=str(e)
     else:
      m.guard();return {'ok':True,'runtime':r,'export':result}
   m.wait(.5)
  raise ValueError('导出结果尚未核验；未重复提交：'+last_error)
 elif op=='export_close':
  # Escape only dismisses our known export result dialog; never clicks share.
  if any(m.attr(w,'AXTitle')=='导出' for w in m.windows()):m.key(53);m.wait(.25)
  if any(m.attr(w,'AXTitle')=='导出' for w in m.windows()):raise ValueError('成片已核验，导出结果窗口需人工关闭')
 else:raise ValueError('未知原生导出操作')
 return {'ok':True,'runtime':r,'draft':r['draft']}
