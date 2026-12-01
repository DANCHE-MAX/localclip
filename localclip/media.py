"""Small FFmpeg helpers; all cuts retain the original input unchanged."""
import math,subprocess,re,os,json,shutil,tempfile,hashlib,uuid
from pathlib import Path
import av,imageio_ffmpeg
from .storage import atomic_json,digest

def probe(path):
 try:
  with av.open(str(path)) as media:
   types={s.type for s in media.streams};duration=float(media.duration/av.time_base) if media.duration else 0
   if not math.isfinite(duration) or duration<=0:raise ValueError('无有效时长')
   return {'duration':duration,'video':'video' in types,'audio':'audio' in types}
 except Exception as error:raise ValueError('无法读取视频，请检查文件是否完整且格式受支持') from error

def plan_chunks(duration):
 if isinstance(duration,bool) or not isinstance(duration,(int,float)) or not math.isfinite(duration) or duration<10:raise ValueError('Video duration must be at least 10 seconds')
 result=[];start=0.0
 while start<duration:
  end=min(float(duration),start+360.0);result.append((start,end))
  if end>=duration:break
  start+=330.0
 return result

def ffmpeg(args):
 result=subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-nostdin','-hide_banner',*map(str,args)],capture_output=True,text=True)
 if result.returncode:raise RuntimeError('视频处理失败；请检查编码格式和可用磁盘空间')
 return result.stderr

def audio(source,target,start,duration):
 target=Path(target)
 if target.is_symlink():raise ValueError('音频缓存路径异常')
 if target.exists():
  try:
   info=probe(target)
   if info['audio'] and abs(info['duration']-duration)<=.25:return
  except ValueError:pass
  target.unlink()
 target.parent.mkdir(parents=True,exist_ok=True);temp=target.with_name('.'+target.stem+'.'+uuid.uuid4().hex+'.tmp.wav')
 try:
  ffmpeg(['-v','error','-ss',start,'-i',source,'-t',duration,'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',temp])
  info=probe(temp)
  if not info['audio'] or abs(info['duration']-duration)>.25:raise ValueError('提取的音频不完整')
  os.replace(temp,target)
 finally:
  if temp.exists():temp.unlink()


def frames(source,folder,start,duration):
 folder=Path(folder)
 if folder.is_symlink():raise ValueError('画面缓存路径异常')
 marker=folder/'.complete.json';minimum=max(1,math.floor(duration)-1)
 if marker.is_file():
  try:
   manifest=json.loads(marker.read_text());files=sorted(folder.glob('*.jpg'))
   if len(files)>=minimum and manifest=={p.name:digest(p) for p in files}:return files
  except (OSError,ValueError):pass
 folder.parent.mkdir(parents=True,exist_ok=True)
 temp=Path(tempfile.mkdtemp(prefix='.frames-',dir=folder.parent))
 try:
  ffmpeg(['-v','error','-ss',start,'-i',source,'-t',duration,'-vf','fps=1,scale=384:-2',temp/'%03d.jpg'])
  files=sorted(temp.glob('*.jpg'))
  if len(files)<minimum:raise ValueError('抽帧覆盖不足，未用于模型审核')
  atomic_json(temp/'.complete.json',{p.name:digest(p) for p in files})
  if folder.exists():shutil.rmtree(folder)
  temp.replace(folder);return sorted(folder.glob('*.jpg'))
 finally:
  if temp.exists():shutil.rmtree(temp)


def quiet_gaps(audio_path):
 result=ffmpeg(['-nostats','-i',audio_path,'-af','silencedetect=noise=-35dB:d=0.16','-f','null','-'])
 starts=[float(x) for x in re.findall(r'silence_start:\s*([\d.]+)',result)];ends=[float(x) for x in re.findall(r'silence_end:\s*([\d.]+)',result)]
 return [(a,b) for a,b in zip(starts,ends) if b>a]

def render(source,target,start,end):
 info=probe(source)
 if not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in (start,end)) or not 0<=start<end<=info['duration'] or not 10<=end-start<=30:raise ValueError('切片时间范围无效')
 target=Path(target);target.parent.mkdir(parents=True,exist_ok=True);temp=target.with_name('.'+target.stem+'.tmp.mp4')
 try:
  if temp.exists():temp.unlink()
  ffmpeg(['-v','error','-ss',start,'-i',source,'-t',end-start,'-map','0:v:0','-map','0:a:0','-c:v','libx264','-preset','fast','-crf','18','-c:a','aac','-b:a','192k','-movflags','+faststart',temp])
  actual=probe(temp)
  if not actual['audio'] or not actual['video'] or abs(actual['duration']-(end-start))>.3 or actual['duration']>30.3:raise ValueError('导出音视频核验失败')
  os.replace(temp,target);return actual
 finally:
  if temp.exists():temp.unlink()
