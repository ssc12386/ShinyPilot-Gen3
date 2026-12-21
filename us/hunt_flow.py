"""Bounded disk checkpoints for a single unchanged hunt origin, plus real VBA pause."""
from pathlib import Path
import hashlib
import os
import re
import shutil
import time
from i18n import L
from app_paths import ROOT, short_path

job = None
MIN_FREE = 192 * 1024**2
MAX_BYTES = 64 * 1024**2
NAME = re.compile(r'^([0-9a-f]{32})-([1-9]\d{0,7})-([A-F0-9]{8})-(?:[0-9a-f]{32})\.sgm$')
PART = re.compile(r'^([0-9a-f]{32})-([1-9]\d{0,7})-([A-F0-9]{8})\.part$')

def configure(args):
    global job
    job = args
    # VBA-RR keeps in-memory states as well. Bound the count on very long waits.
    if args.checkpoint_every:
        args.checkpoint_every = max(1000, args.checkpoint_every, ((args.target_wait or 0)+191)//192)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:32]

def directory():
    from automation.target_status import state_dir
    return Path(state_dir())/'pilot005'

def identity(state, mode):
    return hashlib.sha256(('005/'+state+'/'+mode).encode('ascii')).hexdigest()[:32]

def files(folder, key):
    for path in folder.glob(key+'-*.sgm'):
        match=NAME.fullmatch(path.name)
        if match and path.is_file() and not path.is_symlink():
            yield int(match[2]),match[3],path

def seal(folder, key):
    # The bridge closes and renames the slot before publishing a part.
    for p in folder.glob(key+'-*.part'):
        if not PART.fullmatch(p.name) or p.is_symlink():
            continue
        if 0 < p.stat().st_size <= 4*1024**2:
            p.replace(p.with_name(p.stem+'-'+digest(p)+'.sgm'))
    total=0
    states=sorted((p for p in folder.glob('*.sgm') if NAME.fullmatch(p.name) and not p.is_symlink()),
                  key=lambda f:f.stat().st_mtime,reverse=True)
    for idx,p in enumerate(states):
        total+=p.stat().st_size
        if idx>=192 or total>MAX_BYTES:
            p.unlink()

def available(snapshot, mode):
    """Read-only hint for the prediction table. A worker rechecks before loading."""
    state = (snapshot or {}).get('check' if mode=='static' else 'state')
    if not state:
        return []
    try:
        return sorted({n for n,_,_ in files(directory(),identity(state,mode))})
    except OSError:
        return []

def prepare(c, cmds):
    a=job
    if not a or len(cmds)<2 or c.ipc!=os.environ.get("GBA_AGENT_IPC_BASE","")+os.sep+"ipc":
        return
    first = cmds[0]
    words = cmds[1].split()
    if len(words)<2:
        return
    verb=words[0]
    mode='static' if a.static else (a.method or 'scent')
    ready=4 if a.static else 2
    origin=target=0
    trace=verb=='TRACEFILE'
    if trace:
        if first not in ('LOAD '+str(ready),'LOAD 8','MLOAD trace005') or int(words[1])<1000:
            return
        if first in ('LOAD 8','MLOAD trace005'):
            if not getattr(c,'trace_end',None):
                return
            origin,last=c.trace_end
    elif getattr(c, "iv_wait", None) and first == "LOAD 2" and verb == "PRESSAT":
        target = min(c.iv_wait, int(words[4]))
    elif a.target_wait is not None and verb=='PRESSAT' and (first=='LOAD 2' or first.startswith('MLOAD cp_') or first=='MLOAD fish119'):
        origin=int(words[7]) if len(words)>7 else 0
        target=min(a.target_wait,int(words[4])+origin)
    elif a.target_wait is not None and a.static and first=='LOAD 4' and verb=='IDLE':
        target=int(words[1])
    else:
        return
    from emulator.controller import worker_token
    worker_token=worker_token or os.environ.get("PILOT_HUNT_CONTROL","")
    token=worker_token if not trace and re.fullmatch('[0-9a-f]{32}',worker_token) else ''
    folder=directory()
    stem=Path(a.rom).stem
    state=folder.parent/(stem+str(ready)+'.sgm')
    interval,key,skip,expected=0,'',0,'-'
    slot=folder.parent/(stem+'12.sgm')
    slot_text=prefix='-'
    if a.checkpoint_every and state.is_file() and first!='MLOAD fish119':
        try:
            key=identity(hashlib.sha256(state.read_bytes()).hexdigest(),mode)
            if first in ('LOAD 8','MLOAD trace005') and last!=key:
                return
            folder.mkdir(exist_ok=True)
            slot_text=os.path.join(short_path(str(folder.parent)),slot.name)
            prefix=os.path.join(short_path(str(folder)),key+'-')
            (slot_text+prefix).encode('ascii')
            seal(folder,key)
            if slot.exists() or slot.is_symlink():
                if not getattr(c,'slot_warned',False):
                    print(L('[缓存] 槽 12 已占用，保留原存档，本次不用磁盘断点。','[Cache] Slot 12 is occupied. Leaving it untouched and skipping disk checkpoints.'),flush=True)
                    c.slot_warned=True
            else:
                if shutil.disk_usage(str(folder)).free > MIN_FREE+MAX_BYTES:
                    interval=max(1000,a.checkpoint_every)
                if not origin and target>0:
                    for n,s,p in sorted(files(folder,key),reverse=True):
                        if n > target-20 or p.stat().st_size>4*1024**2:
                            continue
                        data=p.read_bytes()
                        if not data or hashlib.sha256(data).hexdigest()[:32]!=p.stem.split('-')[-1]:
                            continue
                        with slot.open('xb') as f:
                            f.write(data)
                        skip,expected=n,s
                        break
        except (OSError,UnicodeError):
            slot_text=prefix='-'
            interval=skip=0
    if not token and not interval and not skip:
        return
    config=Path(c.ipc)/'flow005.txt'
    config.write_text('\n'.join(map(str,[slot_text,prefix,interval,origin,skip,expected,token]))+'\n','ascii')
    return folder,key,origin,skip,trace,token

def chain(c,cmds,timeout,fast):
    wait = getattr(c, "iv_wait", None)
    # Only the primary field press may use this cursor. Offset retries,
    # menu reopenings and Route 119's hook use their own start states.
    if wait and len(cmds) >= 2 and cmds[0] == "LOAD 2" and cmds[1].startswith("PRESSAT "):
        parts = cmds[1].split()
        if len(parts) == 5 and int(parts[4]) == wait + 1000:
            origin = getattr(c, "iv_origin", 0)
            if not 0 < origin < wait:
                origin = 0
            c.iv_origin = 0
            parts[4] = str(wait + 1000 - origin)
            press = " ".join(parts) + f" 0 ivcursor {origin} -1"
            first = "MLOAD ivcursor" if origin else "LOAD 2"
            out = _chain(c, (first, press, *cmds[2:]), timeout, fast)
            if int(out[1]["waited"]) + origin == wait:
                c.iv_origin = wait
            return out
    return _chain(c, cmds, timeout, fast)


def _chain(c,cmds,timeout,fast):
    plan=prepare(c,cmds)
    if not plan:
        return c._chain(*cmds,timeout=timeout,fast=fast)
    folder,key,origin,skip,trace,token=plan
    c.pause_token=token
    c.disk_key=(folder,key) if key else None
    if token:
        print('HUNTCTRL ready',flush=True)
    if skip:
        print(L(f'[缓存] 校验第 {skip:,} 帧的断点。',f'[Cache] Checking frame {skip:,}.'),flush=True)
    try:
        out=c._chain(cmds[0],'FLOW',*cmds[1:],timeout=timeout,fast=fast)
        pos=int(out.pop(1).get('resume',0))
        if skip:
            print(L(f'[缓存] 核对后从第 {pos:,} 帧开始执行。',f'[Cache] Verified start frame {pos:,}.'),flush=True)
        if trace and ('SAVE 8' in cmds or 'MSAVE trace005' in cmds):
            c.trace_end=(origin+int(cmds[1].split()[1]),key)
        return out
    finally:
        if token:
            print('HUNTCTRL done',flush=True)
            for suffix in ('.parked','.hold'):
                try:(Path(c.ipc)/(token+suffix)).unlink()
                except OSError:pass
        c.pause_token=''
        c.disk_key=None
        if key:
            try:seal(folder,key)
            except OSError:pass

def service(c):
    """Called by the controller's poll loop. True suspends only the wait timer."""
    disk=getattr(c,'disk_key',None)
    if disk and time.monotonic()>=getattr(c,'next_seal',0):
        c.next_seal=time.monotonic()+2
        try:
            if next(disk[0].glob(disk[1]+'-*.part'),None):
                seal(*disk)
        except OSError:pass
    token=getattr(c,'pause_token','')
    if not token:
        return False
    base=Path(c.ipc)
    if not (base/(token+'.parked')).exists():
        if getattr(c,'parked',False):
            print('HUNTCTRL resumed',flush=True)
        c.parked=False
        c.sent_resume=False
        return False
    if not getattr(c,'parked',False):
        print('HUNTCTRL paused',flush=True)
        c.parked=True
    if not (base/(token+'.hold')).exists() and not getattr(c,'sent_resume',False):
        from emulator.launcher import menu_command
        c.sent_resume=menu_command(c.ipc,40014)
    return True
