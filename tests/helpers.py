import subprocess
from pathlib import Path
import imageio_ffmpeg

TEXT='这件外套采用柔软的摇粒绒面料。宽松版型方便里面叠穿。'

def make_video(path,duration=40):
 command=[imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-f','lavfi','-i','color=c=teal:s=320x180:r=10','-f','lavfi','-i','aevalsrc=if(between(mod(t\\,40)\\,0\\,1)+between(mod(t\\,40)\\,19\\,21)+between(mod(t\\,40)\\,35\\,40)\\,0\\,0.3*sin(2*PI*440*t)):s=16000','-t',str(duration),'-c:v','libx264','-preset','ultrafast','-c:a','aac','-movflags','+faststart',str(path)]
 subprocess.run(command,check=True,capture_output=True);return Path(path)

class FakeModel:
 def __init__(self,fail=False,reject=False):self.calls=[];self.usage=[];self.fail=fail;self.reject=reject
 def review(self,prompt,audio=None,images=(),**kwargs):
  self.calls.append((prompt,audio,len(images)))
  if 'automatic speech recognition' in prompt:
   assert audio and Path(audio).is_file()
   return {'transcript':TEXT,'segments':[{'id':0,'start':1.,'end':19.,'text':TEXT}]}
  if '以下为直播完整转写' in prompt:return {'clips':[{'start':1.,'end':19.,'reason':'面料和版型介绍','first_words':'这件','last_words':'叠穿'}]}
  if self.fail:raise RuntimeError('模拟模型失败')
  assert audio and Path(audio).is_file() and len(images)>=10
  if self.reject:return {'accept':False,'reason':'模拟：末句不完整'}
  return {'accept':True,'boundary_complete':True,'boundary_reason':'首尾语义完整','transcript':TEXT,'candidate':{'kind':'product_explanation','complete':True,'product':'摇粒绒外套','facts':[{'type':'material','quote':'柔软的摇粒绒面料'},{'type':'fit','quote':'宽松版型方便里面叠穿'}],'information_score':4,'completeness_score':4,'filler_ratio':0.05,'reason':'独立讲清面料与版型'},'visual_review':{'matches_product':True,'complete':True,'product_visible_ratio':1,'empty_ratio':0,'reason':'模拟画面匹配'}}
