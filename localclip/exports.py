"""Verified native exports, isolated from FFmpeg screening outputs."""
import json,re,math
from pathlib import Path
import av
from .storage import atomic_json,digest,stamp

EXPORT_OPS=['export_open','export_folder_open','export_folder_path','export_folder_confirm','export_settings','export_submit','export_wait','export_close']

def export_folder(root,plan_id,clip):
 if not isinstance(plan_id,str) or not re.fullmatch('[a-f0-9]{24}',plan_id) or isinstance(clip,bool) or not isinstance(clip,int) or not 0<=clip<50:raise ValueError('导出记录无效')
 root=Path(root);folder=root/plan_id/f'clip_{clip+1:03d}'
 if any(p.is_symlink() for p in (root,root/plan_id,folder)):raise ValueError('导出目录不可为符号链接')
 folder.mkdir(parents=True,exist_ok=True)
 return folder

def checked_path(folder,path):
 path=Path(path)
 if path.is_symlink() or path.parent.resolve()!=folder.resolve() or path.suffix.lower()!='.mp4':raise ValueError('成片位置未确认')
 return path

def verify_output(root,plan_id,clip,path,expected,evidence):
 folder=export_folder(root,plan_id,clip);path=checked_path(folder,path)
 if not path.is_file() or path.stat().st_size<=0:raise ValueError('剪映尚未生成完整成片')
 if not isinstance(expected,(int,float)) or isinstance(expected,bool) or not math.isfinite(expected) or not 0<expected<=3600:raise ValueError('导出时长无效')
 before=path.stat();counts={'audio':0,'video':0};ends={'audio':0.,'video':0.};coverage={'audio':0.,'video':0.}
 try:
  with av.open(str(path)) as media:
   duration=float(media.duration/av.time_base) if media.duration else 0
   if abs(duration-expected)>.15:raise ValueError('原生成片时长与当前草稿不一致')
   for packet in media.demux():
    kind=packet.stream.type
    if kind not in counts:continue
    for frame in packet.decode():
     counts[kind]+=1
     if frame.time is None or not math.isfinite(float(frame.time)):raise ValueError('成片声画时间戳缺失')
     at=float(frame.time);length=frame.samples/frame.sample_rate if kind=='audio' else float(packet.stream.average_rate or 30)**-1
     if at-ends[kind]>.1:raise ValueError('成片声画存在起始空缺或时间断层')
     coverage[kind]+=max(0.,at+length-max(at,ends[kind]));ends[kind]=max(ends[kind],at+length)
 except ValueError:raise
 except Exception as e:raise ValueError('原生成片尚未完整可读') from e
 if not all(counts.values()) or min(ends.values())<expected-.15 or min(coverage.values())<expected-.15:raise ValueError('原生成片声画覆盖不足')
 sha=digest(path);after=path.stat()
 if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise ValueError('成片仍在写入，尚未验收')
 result={'plan_id':plan_id,'clip':clip,'file':path.name,'sha256':sha,'duration':duration,'size_bytes':after.st_size,'verified_at':stamp(),'origin':'jianying_native','evidence':evidence}
 atomic_json(folder/'result.json',result);return result

def export_file(root,plan_id,clip):
 folder=export_folder(root,plan_id,clip);record=folder/'result.json'
 if record.is_symlink():raise ValueError('导出记录无效')
 result=json.loads(record.read_text());path=checked_path(folder,folder/result['file'])
 if not path.is_file() or digest(path)!=result['sha256']:raise ValueError('成片已改变，请保留记录核对')
 return path
