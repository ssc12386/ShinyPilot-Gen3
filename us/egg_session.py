from struct import unpack_from
"""Private emulator copy. Every selection is verified against the actual egg."""
import os, shutil, uuid, time, ctypes
from pathlib import Path
from app_paths import ROOT,short_path
from emulator.controller import Controller,BASE,BridgeError
from emulator.launcher import VbaProcess
from automation.static_hunt import RAMS
from automation.save_info import copy_for_emulator
from egg_data import decode,u
from i18n import L
from rng.pokemon import is_shiny
from egg_predict import calibrate, dominant_model, predict, advance, parent_traits, egg_pid, generation_table, pickup_table

def matches_ivs(mon,rules):
    for stat,op,n in rules:
        v=mon['ivs'][stat]
        if not (v==n,v>=n,v<=n)[op]:return False
    return True

class EggSession:
    def __init__(self,rom,code,save,folder=None,base=None):
        self.code=code
        self.ram=RAMS[code]
        self.rom=Path(rom)
        self.save=Path(save)
        self.folder=Path(folder or ROOT)/'egg_sessions'/uuid.uuid4().hex[:12]
        self.base=Path(base or BASE)/self.folder.name
        self.v=None
        self.mark=None
        self.rs=code.startswith(('AXV','AXP'))
        self.em=code.startswith('BPE')
        self.offset=0x3030 if self.em else 0x2f9c if self.rs else 0x2f80
    def _connect(self,script,progress):
        # A menu handle may appear before VBA has finished opening the ROM.
        handle=getattr(self.v.proc,'_handle',None) or getattr(self.v.proc,'_h',None)
        if handle:ctypes.windll.user32.WaitForInputIdle(ctypes.c_void_p(int(handle)),2500)
        time.sleep(.5)
        marker=self.base/'ipc'/'bridge_instance.txt'
        for attempt in range(3):
            if not self.alive():break
            if progress:
                msg=L('正在连接模拟器…','Connecting to VBA…') if not attempt else L('模拟器未响应，正在自动重连…','VBA did not respond. Reconnecting…')
                progress(msg,attempt+1,3)
            try:
                self.v.run_lua(str(script),timeout=5)
            except RuntimeError:
                if not self.alive():break
                time.sleep(.3)
                continue
            # Require a reply from this session and enable keyboard input in
            # the very same frame. Never restart VBA or reload the battery.
            for _ in range(2):
                if not self.alive():break
                try:
                    info=self.c.chain('PING','PASS 1','INFO',timeout=2)[-1]
                except BridgeError:
                    continue
                if info.get('code')!=self.code:
                    raise RuntimeError(L('模拟器中的游戏版本不匹配，请重新选择游戏。','Wrong game. Check the selected version.'))
                if marker.is_file() and marker.stat().st_size:return
                time.sleep(.15)
        if not self.alive():
            raise RuntimeError(L('启动期间模拟器已关闭，请重新打开游戏。','VBA closed during startup. Open the game again.'))
        raise RuntimeError(L('无法连接模拟器，已自动重试两次。请关闭暂停或拦截提示，再重新导入存档。','Could not connect after two retries. Clear any prompts, unpause and reimport your save.'))

    def start(self,source=None,progress=None):
        src=Path(source or ROOT)/'emulator'
        d=self.folder/'vba-rr'
        (d/'battery').mkdir(parents=True)
        self.base.mkdir(parents=True,exist_ok=True)
        for name in ['vba-rr.exe','vba.ini','lua5.1.dll','lua51.dll']:
            shutil.copy2(src/'vba-rr'/name,d/name)
        for name in ('D3DX9_43.dll','D3DCompiler_43.dll'):
            dll=src/'vba-rr'/name
            if dll.is_file():
                shutil.copy2(dll,d/name)
        copy_for_emulator(str(self.save),str(d/'battery'/self.rom.with_suffix('.sav').name))
        ipc=short_path(str(self.base))
        self.c=Controller(timeout=8,ipc=os.path.join(ipc,'ipc'))
        self.v=VbaProcess(str(d/'vba-rr.exe'),str(self.rom),str(self.folder),ipc_base=ipc)
        try:
            self.v.start()
            (self.base/'ipc/vba.pid').write_text(str(self.v.proc.pid))
            self._connect(src/'lua_bridge.lua',progress)
        except Exception:
            if self.v.proc:
                self.v.kill()
                self.v.proc.wait(4)
            raise
    def alive(self):
        return self.v is not None and self.v.proc is not None and self.v.alive()
    def block(self,key):
        a=self.ram.get(key)
        if not a:a=u(self.c.read(self.ram[key+'_ptr'],4),0)
        if not 0x02000000<=a<0x02040000:raise RuntimeError(L('请先进入游戏。','Continue into the game first.'))
        return a
    def info(self):
        sb=self.block('sb1')
        tid=u(self.c.read(self.block('sb2')+10,4),0)
        dc=self.c.read(sb+self.offset,284)
        pp=self.c.read(self.ram['party'],600)
        party=[]
        for i in range(6):
            raw=pp[i*100:i*100+80]
            if raw[19]&2:
                m=decode(raw)
                if i!=len(party) or not m or raw[19]&1:raise ValueError(L('队伍数据异常。','Invalid party data.'))
                party.append(m)
        if not party:raise ValueError(L('请读档进入游戏后重试。','Load your save first.'))
        parents=[decode(dc[o:o+80]) if dc[o+19]&2 else None for o in (0,80 if self.rs else 140)]
        return parents,party,u(dc,280,4 if self.em else 2),tid&65535,tid>>16,256-((u(dc,276)+1)%256)
    def identity(self):
        p,t,pid,tid,sid,left=self.info()
        raw=self.c.read(self.ram['objects'],16*36)
        facing=next((raw[i+24]&15 for i in range(0,len(raw),36)
                     if raw[i]&1 and raw[i+8]==255),None)
        return (tid,sid,pid,tuple((m['pid'],m['otid'],m['species'],m['item'],
                tuple(sorted(m['ivs'].items())),tuple(m['moves'])) if m else None for m in p+t),
                left,facing,self.c.read(self.block('sb1'),6))
    def _replay(self,key,n,commands,cancel):
        # Commands must stay in the same frame as the load, including after a cancellation check.
        if n<0:raise ValueError('Negative frame')
        total=n
        report=getattr(self,'report',None)
        while n>180:
            if report:report(L('正在前往目标帧','Advancing to target frame'),total-n,total)
            if cancel is not None and cancel.is_set():return None
            self.c.chain('MLOAD '+key,'IDLE 180','MSAVE eggWaiting',timeout=15)
            n-=180
            key='eggWaiting'
        if cancel is not None and cancel.is_set():return None
        return self.c.chain('MLOAD '+key,*(['IDLE %d'%n] if n else []),*commands,timeout=15)
    def trial(self,n,cancel=None):
        result=self._replay('eggFinal',n,['INPUTS A:2,_:16','READ %08X 80'%self.addr],cancel)
        return decode(bytes.fromhex(result[-1]['_raw'])) if result else None
    def valid(self,m):
        return (m and m['is_egg'] and (m['pid'] if self.em else m['pid']&65535)==self.expected)
    def generate(self,count,cancel,progress,shiny=True,nature=None,first=False):
        self.mark=None
        pp,t,pid,tid,sid,left=self.info()
        before=self.identity()
        if not self.em or pid or not all(pp) or len(t)>=6 or before[-1] not in (bytes([47,0,7,0,0,32]),bytes([46,0,7,0,0,32])):
            raise ValueError(L('请在绿宝石 117 号道路，在栅栏缺口下方 (46, 7) 或 (47, 7) 站好，下车并关闭菜单。需要两只亲代、队伍空位且没有待领蛋。','Emerald only. Stand at (46, 7) or (47, 7) on Route 117 on foot, menus closed. Two parents, one free slot and no pending egg required.'))
        c=self.c
        base=self.block('sb1')
        dc=base+self.offset
        c.chain('PASS 0','MSAVE eggStart')
        rows=[]
        try:
            c.set_fast(True)
            for j in range(left):
                if cancel.is_set():return []
                x,y,g,num=unpack_from('<hhBB',c.read(base,6))
                if x not in (46,47) or (y,g,num)!=(7,0,32):raise ValueError(L('偏离步行路线，请下车后重试。','Off route. Dismount and retry.'))
                self.move='INPUTS '+('LEFT' if x==47 else 'RIGHT')+':12,_:23'
                if j==left-1:break
                progress(L('步行至判定前','Walking'),j+1,left)
                c.call(self.move)
                if (u(c.read(dc+276,4),0)&255)!=(255-left+j+1)%256:
                    raise ValueError(L('步数不同步，请下车并关闭菜单。','Step mismatch. Dismount and close menus.'))
            from automation.tid_sid import GAMES as TG
            score,stone=parent_traits(self.rom,pp)
            c.call('SETRNG','%08X'%self.ram['rng'])
            # Freeze wandering NPCs during the long wait. Close the menu and
            # immediately hold the last walking direction on the selected frame.
            self.move=self.move.replace('INPUTS ','INPUTS B:2,').replace(':12,',':21,')
            c.call('MSAVE eggBeforeMenu')
            for attempt,wait in enumerate((0,37,89,151)):
                if cancel.is_set():return []
                if attempt:progress(L('时机波动，正在重新校准','Timing varied. Recalibrating'),attempt,4)
                r=c.chain('MLOAD eggBeforeMenu','IDLE %d'%wait,'INPUTS START:3,_:60',
                          'MSAVE eggStep','SEED','READ %08X 4'%(TG[self.code]['cb2']+32),timeout=15)
                seed=int(r[-2]['seed'],16)
                clock=u(bytes.fromhex(r[-1]['_raw']),0)
                model=self._generation_model(seed,clock,score,stone,dc,cancel,progress)
                if cancel.is_set():return []
                if model:break
            else:raise ValueError(L('无法稳定校准生蛋时机，已回到起点。请下车、关闭菜单后重新读取。','Unstable timing. Restored to start. Dismount, close menus and retry.'))
            delay,extra=model
            rows=generation_table(seed,clock+extra,delay,score,stone,count,cancel,progress,shiny,nature,tid,sid,first)
        finally:self.restore()
        if rows and not cancel.is_set():self.mark=before;self.report=progress
        return rows
    def _generation_model(self,seed,clock,score,stone,dc,cancel,progress):
        # A menu exit can consume a different number of RNG calls. A single
        # contradictory sample (including a missing egg) invalidates this anchor.
        possible={(d,e) for d in range(15,55) for e in range(12,45)}
        seen=set()
        def probe(n):
            if cancel.is_set():return False
            seen.add(n)
            progress(L('校准生蛋时机','Calibrating generation'),len(seen),30)
            r=self._replay('eggStep',n,['SEED',self.move,'READ %08X 8'%(dc+276)],cancel)
            if r is None:return False
            data=bytes.fromhex(r[-1]['_raw'])
            if data[0]!=255 or int(r[-3]['seed'],16)!=advance(seed,n):return False
            actual=u(data,4)
            rolls={d:advance(seed,n+d) for d in range(15,55)}
            possible.difference_update([(d,e) for d,e in possible
                if egg_pid(rolls[d],clock+n+e,score,stone)!=actual])
            return bool(possible)
        for n in (0,8,17,29,61,3,11,34,50,75,102,117,*range(18,29)):
            if not probe(n):return None
            if len(possible)==1:break
        else:return None
        delay,extra=next(iter(possible))
        # Validate independent predicted hits throughout the wait, including
        # a replay across the same 180-frame boundary used by Run selected.
        for start in (0,10,35,80,125,181):
            for n in range(start,start+64):
                if n not in seen and egg_pid(advance(seed,n+delay),clock+n+extra,score,stone):
                    if not probe(n):return None
                    break
            else:return None
        return delay,extra
    def produce(self,row,cancel=None):
        if not self.mark or self.identity()!=self.mark:raise ValueError(L('游戏状态已变化，请重新搜索。','State changed. Search again.'))
        self.mark=None
        self.c.chain('PASS 0','MLOAD eggStep')
        try:
            self.c.set_fast(True)
            if self._replay('eggStep',row[0],[self.move],cancel) is None:
                self.restore()
                return False
            if self.info()[2]!=row[1]['pid']:raise ValueError(L('生蛋结果不一致，已取消。','Egg mismatch. Cancelled.'))
            self.c.inputs('_:45')
            if self.c.read(self.block('sb1'),1)[0]==46:self.c.inputs('RIGHT:12,_:23')
            self.c.inputs('UP:48,_:30')
            if cancel is not None and cancel.is_set():
                self.restore()
                return False
            self.c.chain('SAVE 9','RELEASE','PASS 1')
            return True
        except Exception:
            self.restore()
            raise
        finally:self.c.set_fast(False)
    def _probe(self,key,n=0):
        args=['MLOAD '+key]
        if n:args.append('IDLE %d'%n)
        result=self.c.chain(*args,'SEED','INPUTS A:2,_:16','READ %08X 80'%self.addr,timeout=15)
        return int(result[-3]['seed'],16),decode(bytes.fromhex(result[-1]['_raw']))
    def _pickup_rows(self,count,parents,cancel,progress,accept):
        c=self.c
        c.call('SETRNG','%08X'%self.ram['rng'])
        samples=[]
        # The frozen dialog advances the primary RNG once per frame. Fit
        # only short, independent trials and hold back distant verification.
        for i,n in enumerate((0,1,2,3,4,5,6,7,17,63,181,263)):
            if cancel.is_set():return []
            progress(L('校准领取时机','Calibrating pickup'),i+1,12)
            seed,m=self._probe('eggFinal',n)
            if not self.valid(m):continue
            samples.append((n,seed,m))
        for skip in range(min(5,len(samples)-6)):
            anchor,start,template=samples[skip]
            base=advance(start,-anchor)
            if any(advance(base,n)!=s for n,s,m in samples[skip:]):continue
            fit=[(s,m) for _,s,m in samples[skip:-2]]
            model=calibrate(fit,self.em,parents)
            if not model or not all(predict(s,model,self.em,parents,template)==m for _,s,m in samples[-2:]):
                model=dominant_model(samples[skip:],self.em,parents)
                if model:
                    progress(L('检测到个体值时机波动，领取时将复核','IV timing varied. Will verify on pickup'),1,1)
            if model:
                self.pickup_model=model
                known={n-anchor:m for n,s,m in samples[skip:]}
                rows=pickup_table(start,model,self.em,parents,template,max(0,count-anchor),cancel,progress,accept,known)
                if anchor and rows:
                    if accept:rows[0][0]+=anchor
                    else:rows.shift(anchor)
                return rows
        return None
    def search(self,count,cancel,progress,accept=None):
        self.mark=None
        c=self.c
        parents,party,self.expected,tid,sid,_=self.info()
        if not self.expected or not all(parents) or len(party)>=6:
            raise ValueError(L('需要两只亲代、一枚待领蛋和至少一个队伍空位。','Requires two parents, a pending egg and an empty party slot.'))
        self.addr=self.ram['party']+100*len(party)
        before=self.identity()
        c.chain('PASS 0','MSAVE eggStart')
        rows=[]
        try:
            c.set_fast(True)
            # A dialogue transition can land on a frame with unstable timing.
            # Replay only the approach to the confirmation from the same pending
            # egg. Do not regenerate an egg or relax the independent checks.
            for attempt,delay in enumerate((0,11,37,73)):
                if cancel.is_set():return []
                if attempt:
                    progress(L('正在重新校准领蛋时机','Recalibrating pickup'),attempt,3)
                    c.chain('MLOAD eggStart','IDLE %d'%delay)
                for j in range(52):
                    if cancel.is_set():return []
                    progress(L('正在定位领蛋对话','Finding pickup dialog'),j+1,52)
                    data=c.chain('MSAVE eggFinal','INPUTS A:2,_:16','READ %08X 80'%self.addr)
                    if self.valid(decode(bytes.fromhex(data[-1]['_raw']))):break
                else:raise RuntimeError(L('未领到蛋。请站在培育屋爷爷面前，面朝他，不要先对话。','Face the Day-Care Man next to him before starting a conversation.'))
                rows=self._pickup_rows(count,parents,cancel,progress,accept)
                if rows is not None:break
            else:raise ValueError(L('领取乱数校准未通过，已保留待领蛋。请面朝爷爷重新读取。','Pickup calibration failed. Egg retained. Face the Day-Care Man and retry.'))
        finally:
            self.restore()
        if rows and not cancel.is_set():self.mark=before;self.report=progress
        return rows
    def restore(self):
        try:
            self.c.chain('MLOAD eggStart','RELEASE','PASS 1',timeout=5)
        except Exception:
            self.mark=None
            if self.alive():self.v.stop_wild_bridge()
            raise
        finally:self.c.set_fast(False)
    def take(self,row,cancel=None,accept=None):
        if not self.mark or self.mark!=self.identity():
            self.mark=None
            raise ValueError(L('位置、队伍或待领蛋有变化，请重新搜索。','Game state changed. Search again.'))
        self.mark=None
        self.c.call('PASS',0)
        try:
            self.c.set_fast(True)
            m=self.trial(row[0],cancel)
            if cancel is not None and cancel.is_set():
                self.restore()
                return None
            if (accept and self.valid(m) and m['pid']==row[1]['pid'] and m!=row[1] and accept(m)):
                # Automatic mode may use a different IV timing only when
                # the actual egg still passes every requested constraint.
                row[1]=m
            if not self.valid(m) or m!=row[1] or self.info()[2]:
                raise RuntimeError(L('实际结果不一致，已取消领取。','Result mismatch. Pickup cancelled.'))
            if cancel is not None and cancel.is_set():
                self.restore()
                return None
            self.c.call('SAVE',10)
        except Exception:
            self.restore()
            raise
        # A handoff failure after SAVE 10 must never trigger a second pickup.
        try:self.c.call('RELEASE ; PASS 1 ; QUIT')
        except Exception:pass
        try:return self.v.stop_wild_bridge()
        except Exception:return False
