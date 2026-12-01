"""Independent source-to-clips pipeline with absolute timing and durable checkpoints."""
import copy,hashlib,json,math,zipfile
from pathlib import Path
from . import media
from .storage import atomic_json,digest,stamp
from .prompts import SOURCE_PROMPT,ASR_SCHEMA,SELECT_PROMPT,SELECT_SCHEMA,EXACT_PROMPT
from .policy import validate_candidate,validate_visual
from .boundaries import finite,safe_bounds,acoustic_locator,require_boundary

class Cancelled(Exception):pass

def validate_transcript(value,duration):
 # ASR commonly rounds seconds to two decimals. Permit only that rounding
 # at the audio endpoint; the transport's raw model receipt stays unchanged.
 if not isinstance(value,dict):raise ValueError('转写未完整返回，已保留模型回执')
 transcript=copy.deepcopy(value);segments=transcript.get('segments');text=transcript.get('transcript');previous=0
 if not isinstance(text,str) or not text.strip() or not isinstance(segments,list) or not 1<=len(segments)<=100:raise ValueError('转写未完整返回，已保留模型回执')
 for segment in segments:
  if not isinstance(segment,dict) or not all(finite(segment.get(k)) for k in ('start','end')) or not (0<=segment['start']<segment['end']<=duration+.005+1e-9 and previous-segment['start']<=1e-6) or not isinstance(segment.get('text'),str) or not segment['text'].strip():raise ValueError('转写时间信息异常，未继续剪辑')
  segment['end']=min(segment['end'],duration)
  if segment['start']>=segment['end']:raise ValueError('转写时间信息异常，未继续剪辑')
  previous=segment['end']
 return transcript

def overlaps(start,end,clips):return any(start<c['end'] and end>c['start'] for c in clips)

def export(job,folder):
 public={k:v for k,v in job.items() if k not in ('source_file','worker_active')}
 atomic_json(folder/'report.json',public)
 if not job['clips']:job['bundle']=None;return
 target=folder/'clips.zip';temporary=folder/'.clips.zip.tmp'
 manifest={'source_name':job['name'],'source_sha256':job['source_sha256'],'status':job['status'],'scan_complete':job.get('scan_complete',False),'processed_until':job.get('processed_until',0),'clips':job['clips'],'note':'模型筛选与抽帧审核结果，使用前请回看；源视频未修改。'}
 with zipfile.ZipFile(temporary,'w',zipfile.ZIP_STORED,allowZip64=True) as z:
  for clip in job['clips']:
   path=folder/'clips'/clip['file']
   if digest(path)!=clip['sha256']:raise ValueError('已导出的切片发生改变，请保留任务核对')
   z.write(path,clip['file'])
  z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2))
 with zipfile.ZipFile(temporary) as z:
  if z.testzip() is not None:raise ValueError('压缩包完整性校验失败')
 temporary.replace(target);job['bundle']='clips.zip';job['bundle_sha256']=digest(target)

def run(job,folder,client,update,stop):
 folder=Path(folder);source=folder/job['source_file'];options=job.get('options',{});maximum=options.get('max_clips',20);candidate_limit=options.get('candidates_per_chunk',4)
 def check():
  if stop():raise Cancelled()
 def save(phase=None):
  if phase:job['phase']=phase
  job['updated_at']=stamp();old={r['request_key']:r for r in job.get('usage',[]) if 'request_key' in r}
  old.update({r['request_key']:r for r in client.usage if 'request_key' in r});job['usage']=list(old.values());update()
 try:
  check()
  if digest(source)!=job['source_sha256']:raise ValueError('导入视频已改变，已停止处理')
  chunks=media.plan_chunks(job['duration']);job.update(status='running',error=None,scan_complete=False,chunk_total=len(chunks));save('正在分析视频')
  for index,(offset,end) in enumerate(chunks):
   if index in job['chunks_done']:continue
   check()
   if len(job['clips'])>=maximum:break
   job['chunk_current']=index+1;job['progress']=int(100*len(job['chunks_done'])/len(chunks));save(f'第 {index+1}/{len(chunks)} 段 · 转写讲解')
   window=folder/'windows'/f'{index:04d}';window.mkdir(parents=True,exist_ok=True);wav=window/'source.wav';duration=end-offset
   media.audio(source,wav,offset,duration);check()
   transcript=client.review(SOURCE_PROMPT+'\n实际时长：'+str(duration),audio=wav,max_output_tokens=8000,schema=ASR_SCHEMA)
   transcript=validate_transcript(transcript,duration)
   atomic_json(window/'transcript.json',transcript);check();save(f'第 {index+1}/{len(chunks)} 段 · 筛选商品讲解')
   selection=client.review(SELECT_PROMPT+'\n'+json.dumps(transcript,ensure_ascii=False),max_output_tokens=5000,schema=SELECT_SCHEMA)
   candidates=selection.get('clips')
   if not isinstance(candidates,list):raise ValueError('候选筛选格式无效')
   atomic_json(window/'selection.json',selection);check();gaps=media.quiet_gaps(wav)
   limited=False
   for ci,candidate in enumerate(candidates[:candidate_limit]):
    check()
    if len(job['clips'])>=maximum:
     limited=True;break
    if any(c.get('window')==index and c.get('candidate_index')==ci for c in job['clips']+job['rejected']):continue
    save(f'第 {index+1}/{len(chunks)} 段 · 核对第 {ci+1} 个候选')
    try:
     if not isinstance(candidate,dict):raise ValueError('候选格式不正确')
     try:a,b=safe_bounds(candidate.get('start'),candidate.get('end'),gaps,duration)
     except ValueError:a,b=acoustic_locator(candidate.get('start'),candidate.get('end'),gaps,duration)
     start,finish=round(offset+a,3),round(offset+b,3)
     if overlaps(start,finish,job['clips']):raise ValueError('与已导出切片重叠，已去重')
    except ValueError as error:
     job['rejected'].append({'window':index,'candidate_index':ci,'reason':str(error)});save();continue
    evidence=window/f'candidate_{ci:02d}';evidence.mkdir(exist_ok=True);audio=evidence/'audio.wav';media.audio(source,audio,start,finish-start);images=media.frames(source,evidence/'frames',start,finish-start)
    if len(images)<10:raise ValueError('候选画面证据不足')
    check();exact=client.review(EXACT_PROMPT+'\n实际时长：'+str(finish-start),audio=audio,images=images,max_output_tokens=4000);atomic_json(evidence/'review.json',exact);check()
    try:
     require_boundary(exact);candidate={**exact['candidate'],'first_id':0,'last_id':0}
     clip=validate_candidate(candidate,[{'id':0,'start':start,'end':finish,'text':exact['transcript']}],job['duration']);clip['visual_review']=validate_visual(exact['visual_review'])
    except (ValueError,KeyError,TypeError) as error:
     job['rejected'].append({'window':index,'candidate_index':ci,'start':start,'end':finish,'reason':str(error)});save();continue
    check();save('正在导出合格切片');filename=f'clip_{len(job["clips"])+1:03d}.mp4';target=folder/'clips'/filename;info=media.render(source,target,start,finish)
    clip.update(file=filename,sha256=digest(target),duration_seconds=info['duration'],window=index,candidate_index=ci,boundary_review=exact['boundary_reason']);job['clips'].append(clip);save()
   # If the target interrupts a chunk's remaining candidates, do not claim full scan.
   if not limited:job['chunks_done'].append(index);job['processed_until']=end
   save()
  job['scan_complete']=len(job['chunks_done'])==len(chunks)
  job['status']='complete' if job['clips'] else 'no_qualifying_clips';job['progress']=100 if job['scan_complete'] else int(100*len(job['chunks_done'])/len(chunks))
  save('处理完成' if job['scan_complete'] else '已达到条数目标，剩余内容未继续扫描')
 except Cancelled:
  job['status']='paused';save('已暂停，已完成结果保留')
 except Exception as error:
  job['status']='partial_failed' if job['clips'] else 'failed';job['error']=str(error) if isinstance(error,(RuntimeError,ValueError)) else '处理出现异常，已保留任务记录';save('部分片段已导出，后续处理失败' if job['clips'] else '处理未完成')
 finally:
  try:export(job,folder)
  except Exception:
   job['status']='partial_failed' if job['clips'] else 'failed';job['error']='打包未完成，已导出的单条切片仍保留';job['bundle']=None
  save()
 return job
