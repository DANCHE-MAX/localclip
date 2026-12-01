"""Observed acoustic boundaries and exact-audio completeness checks."""
import math,re

def propose(gaps,duration,exclude):
    result=[];previous=-100
    for a,b in gaps:
        start=max(0,b-.04)
        if start-previous<10:continue
        previous=start
        ends=[min(x+.5,y-.03) for x,y in gaps if x>start and y-x>=.12]
        for target in (18,25):
            valid=[end for end in ends if 10<=end-start<=30 and end<=duration
                   and not any(start<e and end>s for s,e in exclude)]
            if valid:
                end=min(valid,key=lambda x:abs(x-start-target))
                pair=(round(start,3),round(end,3))
                if pair not in result:result.append(pair)
    return result

def finite(value):
    return not isinstance(value,bool) and isinstance(value,(float,int)) and math.isfinite(value)

def safe_bounds(start,end,gaps,duration):
    if not all(finite(x) for x in (start,end,duration)) or not 0<=start<end<=duration or not 10<=end-start<=30:
        raise ValueError('Invalid model timing')
    starts=[max(0,b-.04) for a,b in gaps if abs(b-start)<=.6]
    ends=[min(a+.5,b-.03) for a,b in gaps if abs(a-end)<=.6 and b-a>=.12]
    if not starts or not ends: raise ValueError('No observed quiet gap close to model times')
    a=min(starts,key=lambda x:abs(x-start));b=min(ends,key=lambda x:abs(x-end))
    a,b=round(a,3),round(b,3)
    if not 0<=a<b<=duration or not 10<=b-a<=30: raise ValueError('Unsafe snapped duration')
    return a,b

def require_boundary(review):
    if review.get('accept') is not True or review.get('boundary_complete') is not True or not review.get('boundary_reason'):
        raise ValueError(review.get('reason','Audio boundary unverified'))
    transcript=review.get('transcript')
    if not isinstance(transcript,str) or not transcript.strip(): raise ValueError('No exact audio transcript')
    if re.search(r'(而且|但是|因为|如果|所以|然后|并且)[，。！？、\s]*$',transcript):
        raise ValueError('Unfinished conjunction at excerpt end')

def acoustic_locator(start,end,gaps,duration):
    if not all(finite(x) for x in (start,end,duration)) or not 0<=start<end<=duration:
        raise ValueError('Invalid approximate locator')
    windows=propose(gaps,duration,[])
    windows=[(a,b) for a,b in windows if abs((a+b-start-end)/2)<=12]
    if not windows: raise ValueError('No nearby observed acoustic window')
    return min(windows,key=lambda w:abs((w[0]+w[1]-start-end)/2)+.25*abs(w[1]-w[0]-18))
