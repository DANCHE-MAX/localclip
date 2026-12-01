import copy,unittest
from localclip import pipeline

class TranscriptTimingTests(unittest.TestCase):
 def validate(self,value,duration):
  validator=getattr(pipeline,'validate_transcript',None)
  self.assertTrue(callable(validator),'ASR timestamps need precision-aware validation')
  return validator(value,duration)
 def transcript(self,end):
  return {'transcript':'完整原话','segments':[{'id':1,'start':0.0,'end':end,'text':'完整原话'}]}
 def test_centisecond_rounding_keeps_raw_receipt_and_bounds_analysis(self):
  raw=self.transcript(31.18);before=copy.deepcopy(raw)
  normalized=self.validate(raw,31.177333)
  self.assertEqual(raw,before)
  self.assertEqual(normalized['segments'][0]['end'],31.177333)
 def test_seconds_of_overrun_still_blocks(self):
  with self.assertRaises(ValueError):self.validate(self.transcript(35.74),33.236333)
 def test_beyond_rounding_precision_still_blocks(self):
  with self.assertRaises(ValueError):self.validate(self.transcript(31.19),31.177333)
 def test_empty_overlapping_and_nonfinite_segments_still_block(self):
  cases=[{'transcript':'','segments':[]},self.transcript(float('nan')),self.transcript(True),{'transcript':'原话','segments':[{'start':0,'end':3,'text':'原'},{'start':2,'end':5,'text':'话'}]}]
  for value in cases:
   with self.subTest(value=value),self.assertRaises(ValueError):self.validate(value,6)
