"""Private breeding checkpoints. The GUI owns VBA; cancellable workers own one operation."""
import hashlib,json,os,re,shutil,sys,time,uuid
from pathlib import Path
from app_paths import ROOT,short_path
from frame_range import MAX_FRAMES
from egg_session import EggSession
from egg_predict import Forecast
from egg_data import is_shiny
from emulator.controller import Controller,BASE
from i18n import L,child_env
import worker_control

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def put(path,data):
    temp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    os.replace(str(temp),str(path))

def get(path):
    return json.loads(path.read_text(encoding='utf8'))

def invalid():
    return ValueError(L('位置记录已变化或损坏，请重新读取当前位置。','Position expired or damaged. Read position again.'))

def slot(s,n):
    return s.folder/'vba-rr'/'save'/(s.rom.stem+str(n)+'.sgm')

def identity(s):
    return hashlib.sha256(repr(s.identity()).encode()).hexdigest()

def index(s):
    return s.folder.parent/('last_'+s.code+'_'+digest(s.save)+'.json')

def clear(s):
    path=index(s)
    if path.exists() and get(path).get('session')==s.folder.name:path.unlink()

def checkpoint(s,phase,data,rows,req):
    key='eggStep' if phase=='generate' else 'eggFinal'
    if not s.mark or s.identity()!=s.mark:raise invalid()
    try:
        s.c.chain('PASS 0','MLOAD eggStart','SAVE 7','MLOAD '+key,'SAVE 8')
    finally:s.restore()
    meta=dict(version=2,code=s.code,session=s.folder.name,source=digest(s.save),
              ready=uuid.uuid4().hex,identity=identity(s),phase=phase,count=req['count'],
              data=data,rows=rows.dump(),move=getattr(s,'move',None),slots=[digest(slot(s,n)) for n in (7,8)])
    put(s.folder/'ready.json',meta)
    put(index(s),dict(session=s.folder.name,ready=meta['ready'],checksum=digest(s.folder/'ready.json')))
    return meta

def previous(s):
    ref=get(index(s))
    if not isinstance(ref,dict):raise invalid()
    if not re.fullmatch('[0-9a-f]{12}',ref['session']):raise invalid()
    root=s.folder.parent/ref['session']
    path=root/'ready.json'
    if digest(path)!=ref['checksum']:raise invalid()
    m=get(path)
    if not isinstance(m,dict):raise invalid()
    if (m['version']!=2 or m['code']!=s.code or m['source']!=digest(s.save)
            or m['session']!=root.name or m['ready']!=ref['ready'] or m['phase'] not in ('pickup','generate')):raise invalid()
    return m,root

def bind(s,m):
    if m['slots']!=[digest(slot(s,n)) for n in (7,8)] or identity(s)!=m['identity']:raise invalid()
    s.mark=s.identity()
    if m['phase']=='generate':
        if m['move'] not in ('INPUTS B:2,LEFT:21,_:23','INPUTS B:2,RIGHT:21,_:23'):raise invalid()
        s.move=m['move']
    else:
        s.expected=m['data'][2]
        s.addr=s.ram['party']+100*len(m['data'][1])

def checked_position(s):
    # Check both snapshots before opening VBA or copying either slot.
    try:
        m,root=previous(s)
        if type(m['slots']) is not list or len(m['slots'])!=2:raise invalid()
        for n,h in zip((7,8),m['slots']):
            src=root/'vba-rr'/'save'/slot(s,n).name
            if not src.stat().st_size or digest(src)!=h:raise invalid()
        return m,root
    except (OSError,ValueError,KeyError,TypeError):
        raise invalid() from None

def resume(s):
    m,root=checked_position(s)
    if root!=s.folder:
        for n in (7,8):
            shutil.copyfile(str(root/'vba-rr'/'save'/slot(s,n).name),str(slot(s,n)))
    key='eggStep' if m['phase']=='generate' else 'eggFinal'
    try:
        s.c.chain('PASS 0','LOAD 8','MSAVE '+key,'LOAD 7','MSAVE eggStart','RELEASE','PASS 1')
    finally:s.c.set_fast(False)
    bind(s,m)
    m['session']=s.folder.name
    put(s.folder/'ready.json',m)
    put(index(s),dict(session=s.folder.name,ready=m['ready'],checksum=digest(s.folder/'ready.json')))
    return m

def run(s,req,cancel,progress):
    s.report=progress
    op=req['op']
    if op=='resume':
        try:return resume(s)
        except (OSError,ValueError,KeyError,TypeError):raise invalid()
    count=req['count']
    if type(count) is not int or not 1<=count<=MAX_FRAMES:raise invalid()
    if cancel.is_set():return dict(stopped=True)
    if op in ('generate','pickup'):
        try:m,root=previous(s)
        except (OSError,ValueError,KeyError,TypeError):raise invalid()
        if root!=s.folder or m['ready']!=req['ready'] or m['phase']!=op or not Forecast.load(m['rows']).matches(req['row']):raise invalid()
        bind(s,m)
        if cancel.is_set():return dict(stopped=True)
        if op=='pickup':
            progress(L('正在领取并核对结果','Verifying pickup'),1,1)
            released=s.take(req['row'],cancel)
            if released is None:return dict(stopped=True)
            clear(s)
            return dict(received=True,row=req['row'],data=m['data'])
        progress(L('生成蛋并走到爷爷面前','Generating egg'),1,1)
        if s.produce(req['row'],cancel) is False:return dict(stopped=True)
        clear(s)
        progress(L('已保存至槽 9，正在搜索领取目标','Saved to slot 9. Checking pickup frames'),1,1)
    elif op!='capture':raise invalid()
    data=s.info()
    pp,party,pid,tid,sid,steps=data
    if not all(pp) or len(party)>=6:
        raise ValueError(L('请寄存两只亲代，队伍至少留一个空位。','Deposit two parents and leave one free party slot.'))
    if op=='capture':
        if not s.em and not pid and not req.get('wait_for_egg'):
            return dict(data=data,message=L('爷爷还没有蛋。按站位图站好后点「一键等蛋」。','No egg yet. Stand as shown and click Wait for egg.'))
        if pid and req.get('wait_for_egg'):
            return dict(data=data,message=L('爷爷已经有蛋了。面朝他，别按 A，点「读取当前位置」。','An egg is ready. Face the man without pressing A and click Read current position.'))
        path=index(s)
        if path.exists():path.unlink()
    if not pid and not s.em:
        from egg_routes import walk_to_egg,SUPPORTED
        if s.code not in SUPPORTED:raise ValueError(L("请先等爷爷有蛋。","Wait for an egg first."))
        if not walk_to_egg(s,cancel,progress):return dict(stopped=True)
        data=s.info();pid=data[2]
        if not pid:raise ValueError(L('请先等爷爷有蛋，再面朝他读取位置。','Wait for an egg and face the Day-Care Man.'))
    if pid:
        if s.em and req['filters'][0] and not is_shiny(pid,tid,sid):
            return dict(data=data,message=L('这枚蛋已确定为普通蛋。取消「仅闪光」后重新读取可筛选个体值。','This egg is not shiny. Clear Shiny only and read again to search IVs.'))
        phase='pickup'
        rows=s.search(count,cancel,progress)
    else:
        phase='generate'
        rows=s.generate(count,cancel,progress,False,None)
    if cancel.is_set():return dict(stopped=True,data=data)
    if not rows:return dict(data=data,message=L('范围内没有结果，请扩大搜索范围。','No results. Increase the range.'))
    return checkpoint(s,phase,data,rows,req)

class Cancellation:
    def __init__(self,folder):
        self.folder=folder
    def is_set(self):
        return (self.folder/'cancel').exists() or time.time()-(self.folder/'request.json').stat().st_mtime>30

class Attached:
    def __init__(self,c):self.c=c;self.proc=int((Path(c.ipc)/'vba.pid').read_text())
    def alive(self):return self.c._emulator_alive()
    def stop_wild_bridge(self):return False  # Only the GUI owns the verified window handle.

def worker(token):
    from gui import GAMES
    from emulator.controller import acquire_run_lock
    if not re.fullmatch('[0-9a-f]{12}',token):raise invalid()
    folder=Path(ROOT)/'egg_sessions'/token
    req=get(folder/'request.json')
    try:
        if not acquire_run_lock():raise RuntimeError(L('已有任务正在运行。','Another task is running.'))
        code=req['code']
        rom=next(g[2] for g in GAMES.values() if g[1]==code)
        s=EggSession(rom,code,folder/'input.sav')
        s.folder=folder;s.base=Path(BASE)/token
        ipc=s.base/'ipc'
        if (ipc/'vba.pid').read_text().strip()!=str(req['pid']) or digest(ipc/'bridge_instance.txt')!=req['bridge'] or digest(s.save)!=req['source']:raise invalid()
        s.c=Controller(timeout=8,ipc=short_path(str(ipc)))
        s.c.seq=int(req['id'][:7],16)+5000
        s.v=Attached(s.c)
        if not s.alive() or s.c.call('INFO')['code']!=code:raise invalid()
        last=[0,None]
        def progress(msg,n,total):
            now=time.monotonic()
            if now-last[0]>.15 or msg!=last[1] or n==total:
                last[:]=[now,msg]
                print('EGG '+json.dumps([msg,n,total]),flush=True)
        result=run(s,req,Cancellation(folder),progress)
    except Exception as exc:
        import traceback
        traceback.print_exc()
        result=dict(error=str(exc))
    put(folder/'result.json',dict(id=req['id'],result=result))

def dispatch(s,req,abort,progress):
    folder=s.folder
    cancel=folder/'cancel'
    if cancel.exists():cancel.unlink()
    req.update(id=uuid.uuid4().hex,pid=s.v.proc.pid,code=s.code,source=digest(s.save),bridge=digest(s.base/'ipc'/'bridge_instance.txt'))
    put(folder/'request.json',req)
    log=folder/(req['id']+'.log')
    log.touch()
    args = worker_control.command(log) + ['--egg-job', folder.name]
    proc=worker_control.spawn(args,cwd=ROOT,env=child_env(),creationflags=0x08000000)
    try:
        heartbeat=0;deadline=None
        with log.open('rb') as f:
            while proc.poll() is None:
                if abort.is_set() and not deadline:
                    cancel.touch();deadline=time.monotonic()+20
                if deadline and time.monotonic()>deadline:
                    worker_control.cancel(proc)
                    raise RuntimeError(L('已中止超时任务，请重新读取当前位置。','Timed out. Read position again.'))
                if time.monotonic()>heartbeat:
                    (folder/'request.json').touch();heartbeat=time.monotonic()+3
                for line in f:
                    if line.startswith(b'EGG '):
                        try:progress(*json.loads(line[4:]))
                        except ValueError:pass
                time.sleep(.06)
    finally:
        if proc.poll() is None:worker_control.cancel(proc)
        worker_control.finish(proc)
    if proc.returncode:raise RuntimeError(L('孵蛋任务异常退出，请重新读取当前位置。','Breeding worker exited. Read position again.'))
    reply=get(folder/'result.json')
    if reply['id']!=req['id']:raise invalid()
    result=reply['result']
    if 'error' in result:raise RuntimeError(result['error'])
    return result
