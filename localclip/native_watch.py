"""Isolated listen-only event watcher. Emits no typed keys or pointer coordinates."""
import os,sys
import Quartz as Q
MAGIC=0x4C434C4950

def main():
 def callback(proxy,typ,event,ref):
  if typ in (Q.kCGEventTapDisabledByTimeout,Q.kCGEventTapDisabledByUserInput):print('blocked',flush=True)
  elif Q.CGEventGetIntegerValueField(event,Q.kCGEventSourceUserData)!=MAGIC:print('manual',flush=True)
  return event
 types=[Q.kCGEventKeyDown,Q.kCGEventLeftMouseDown,Q.kCGEventRightMouseDown,Q.kCGEventOtherMouseDown,Q.kCGEventScrollWheel]
 tap=Q.CGEventTapCreate(Q.kCGSessionEventTap,Q.kCGHeadInsertEventTap,Q.kCGEventTapOptionListenOnly,sum(Q.CGEventMaskBit(t) for t in types),callback,None)
 if tap is None:print('unavailable',flush=True);return 1
 loop=Q.CFRunLoopGetCurrent();source=Q.CFMachPortCreateRunLoopSource(None,tap,0);Q.CFRunLoopAddSource(loop,source,Q.kCFRunLoopCommonModes);Q.CGEventTapEnable(tap,True);print('ready',flush=True)
 parent=os.getppid()
 def alive(timer,info):
  if os.getppid()!=parent:Q.CFRunLoopStop(loop)
 timer=Q.CFRunLoopTimerCreate(None,Q.CFAbsoluteTimeGetCurrent()+1,1,0,0,alive,None);Q.CFRunLoopAddTimer(loop,timer,Q.kCFRunLoopCommonModes);Q.CFRunLoopRun();return 0
if __name__=='__main__':raise SystemExit(main())
