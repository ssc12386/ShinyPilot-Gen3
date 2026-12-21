"""Shared controls for wild and static hunts. No automatic target selection."""
import bisect
import math
import os
import time
import tkinter as tk
import uuid
from pathlib import Path
from i18n import L
from app_paths import ROOT

def clock(frames,rate):
    seconds=math.ceil(max(0,frames)/rate)
    h,left=divmod(seconds,3600)
    return ('%d:'%h if h else '')+'%02d:%02d'%divmod(left,60)

class Tools:
    def __init__(self,o,header,button,panel,green,font):
        self.o=o
        self.app=getattr(o,'app',o)
        self.static=self.app is not o
        self.root=self.app.root
        self.auto=tk.BooleanVar(value=True)
        o.b_refresh=tk.Checkbutton(header,text=L('自动筛选','Auto filter'),variable=self.auto,
                    relief='flat',bg=panel,activebackground=panel,font=(font,10),cursor='hand2')
        o.b_refresh.pack(side='right')
        self.summary=tk.Label(header,bg=panel,fg=green,font=(font,10,'bold'),anchor='e')
        self.summary.pack(side='right',padx=10)
        self.button=button(o.b_stop.master,L('暂停','Pause'),self.toggle)
        self.button.config(state='disabled')
        self.button.pack(side='right',before=o.b_stop,padx=(7,0))
        self.timer=self.best=self.pending=self.signal=None
        self.rate_file=Path(ROOT)/'config'/'speed005.txt'
        self.rate=800
        try:
            old=float(self.rate_file.read_text('ascii'))
            if 20<old<20000:self.rate=old
        except (OSError,ValueError):pass
        self.active=False
        self.auto_run=False
        self.actual=''
        self.game_window=None
        self.speeds=None
        self.points=[]
        self.cache_key=None
        self.filter_context=None
        self.starting=False
        variables=[o.shiny,o.nature,o.gender,o.max_wait]+[v for pair in o.ivs.values() for v in pair]
        if not self.static:variables.append(o.sp_var)
        for variable in variables:variable.trace_add('write',self.change)
        o.ability_box.bind('<<ComboboxSelected>>',self.change,add='+')

    def context(self):
        return (self.o.game.get(),self.o.target_key if self.static else self.o.method.get(),
                self.o.prize.get() if self.static else '')
    def change(self,*args):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer=None
        if self.auto.get() and self.filter_context and not self.o.proc:
            self.timer=self.root.after(700,self.refilter)

    def refilter(self):
        self.timer=None
        if (not self.auto.get() or self.app.any_running() or self.filter_context!=self.context()
                or self.o.proc):
            return
        if self.app.recal.get():return
        try:
            self.o.criteria_args()
            self.starting=True
            self.o.start('search')
        except (ValueError,tk.TclError):
            pass
        finally:self.starting=False

    def begin(self,mode,args,env):
        if self.timer:
            self.root.after_cancel(self.timer)
            self.timer=None
        self.auto_run=self.starting
        if mode in ('capture','search','manual'):
            self.filter_context=None
            self.best=None
            self.summary.config(text='')
        self.actual=''
        self.game_window=None
        self.selected=None
        self.cache_key=None
        self.speeds=None
        if mode=='run':
            idx=getattr(self.o,'executing',None) if self.static else getattr(self.o,'executing_row',None)
            if idx is not None and 0<=idx<len(self.o.rows):self.selected=self.o.rows[idx]
            self.filter_context=None
            self.token=uuid.uuid4().hex
            env['PILOT_HUNT_CONTROL']=self.token

    def ended(self,code):
        if code==0 and self.o.mode in ('search','capture'):
            self.filter_context=self.context()

    def state(self,phase):
        self.active=phase in ('ready','resumed','paused')
        self.paused=phase=='paused'
        self.button.config(state='normal' if self.active else 'disabled',
                           text=L('继续','Resume') if self.paused else L('暂停','Pause'))
        if phase=='paused':
            self.o.wait_progress.hint.config(text=L('已暂停','Paused'))
            self.o.wait_progress.remaining.config(text='')
            self.o.wait_progress.eta_text=''
            self.o.wait_progress.pace.points.clear()
            self.speeds=None
            self.o.status.config(text=L('已暂停，点「继续」恢复','Paused. Click Resume.'))
        if phase=='resumed':
            self.o.wait_progress.hint.config(text=L('请勿操作模拟器','Do not touch VBA'))
            self.o.status.config(text=L('继续等待目标…','Resuming…'))

    def disable(self):
        self.state('done')
        if self.signal:
            try:self.signal.unlink()
            except OSError:pass
            self.signal=None
        self.speeds=None

    def toggle(self):
        if not self.active or not self.o.proc or self.o.proc.poll() is not None:return
        from emulator.controller import IPC
        token=self.o.proc.gate.stem if hasattr(self.o.proc,'gate') else self.token
        self.signal=Path(IPC)/(token+'.hold')
        try:
            if self.paused:self.signal.unlink()
            else:self.signal.touch()
        except OSError as e:
            self.o.log(str(e)+'\n','err')
            return
        self.button.config(state='disabled',text=L('正在继续','Resuming') if self.paused else L('暂停中','Pausing'))

    def feed(self,line):
        if self.static and line.startswith("HUNTGAME "):
            parts=line.split()
            if len(parts)==3 and all(n.isdecimal() and len(n)<=10 for n in parts[1:]):
                self.game_window=tuple(map(int,parts[1:]))
            return True
        if line.startswith('HUNTCTRL '):
            if not getattr(self.o.proc,'cancelled',False):self.state(line.strip().split()[-1])
            return True
        if line.lstrip().startswith(('实际:','Actual:','实际：')):
            self.actual=line.strip().split(':',1)[-1].strip()
        from wait_progress import read_frames
        sample=read_frames(line,self.o.wait_progress.target)
        if sample and sample[0]=='wait' and not getattr(self,'paused',False):
            now=time.monotonic()
            frame=sample[1]
            if self.speeds is None or frame<self.speeds[1]:
                self.speeds=now,frame
            start,prev=self.speeds
            if now-start>4 and frame-prev>=600:
                speed=(frame-prev)/(now-start)
                if 20<speed<20000:
                    self.rate=speed
                    try:self.rate_file.write_text(str(round(speed,2)),'ascii')
                    except OSError:pass
                self.speeds=now,frame
        return False

    def estimate(self,row):
        snap=row.get('snapshot') or {}
        mode='static' if self.static else self.o.method.get()
        key=(snap.get('state'),snap.get('check'),mode,self.app.cp_every.get())
        if self.cache_key!=key:
            from hunt_flow import available
            self.cache_key=key
            self.points=available(snap,mode) if key[-1]!='0' else []
        w=row['wait']
        idx=bisect.bisect_right(self.points,w-20)
        remaining=w-(self.points[idx-1] if idx else 0)
        return '≈'+clock(remaining,self.rate)

    def style(self,i,reason):
        if reason:return ('unavailable',)
        if self.best==i:return ('recommended',)
        return ('a' if i%2==0 else 'b',)

    def insert(self,i,row):
        o=self.o
        if i==0:self.best=None
        o.tree.set(str(i),'eta',self.estimate(row))
        if row.get('shiny') and not row.get('unavailable') and not (row.get('snapshot') or {}).get('error'):
            if self.best is None or row['wait']<o.rows[self.best]['wait']:
                old,self.best=self.best,i
                if old is not None:o.tree.item(str(old),tags=self.style(old,None))
                o.tree.item(str(i),tags=('recommended',))
                self.summary.config(text=L(f"最近闪光  {row['wait']:,} 帧",f"Nearest shiny  {row['wait']:,} f"))

    def refresh(self):
        self.cache_key=None
        if not self.o.rows:
            self.summary.config(text='')
            return
        self.best=None
        self.summary.config(text='')
        for i,row in enumerate(self.o.rows):
            if not self.o.tree.exists(str(i)):continue
            if 'unavailable' not in self.o.tree.item(str(i),'tags'):
                self.insert(i,row)

    def result(self):
        row=getattr(self,'selected',None)
        if not row:return
        o=self.o
        win=tk.Toplevel(self.root)
        win.title(L('保留闪光', 'Other shiny') if getattr(o, 'other_shiny', False) else L('命中结果','Hunt result'))
        win.transient(self.root)
        win.resizable(False,False)
        box=tk.Frame(win,bg='white',padx=21,pady=16)
        box.pack(fill='both',expand=True)
        name=o.tree.set(str(o.rows.index(row)),'species') if row in o.rows else row['species']
        def label(text,size=10,color='#162e4a'):
            tk.Label(box,text=text,anchor='w',justify='left',bg='white',fg=color,
                     font=('Microsoft YaHei UI',size),wraplength=495).pack(anchor='w',pady=4)
        if getattr(o, 'other_shiny', False):
            label(L('已保留另一只闪光，未命中所选目标', 'Different shiny kept. Selected target missed.'), 13, '#a54012')
        else:
            heading = L('回档后命中  ', 'Matched after retry  ') if row.get('retried') else L('命中所选目标  ', 'Target matched  ')
            label(heading + name, 14, '#087750')
        label(L('预测  ','Predicted  ')+f"PID {row['pid']}   {row['nature']}   IV "+' / '.join('/'.join(map(str,v)) for v in row.get('iv_options',[row['ivs']])))
        if self.actual:label(L('实际  ','Actual  ')+self.actual)
        window=self.game_window if self.static else None
        if self.static:
            warning=getattr(o,'handoff_warning','')
            if warning:
                label(warning,11,'#a54012')
            elif getattr(o,'manual',False):
                label(L('按键已交还。点击「回到游戏」继续操作。','Controls released. Click Return to game to continue.'),11,'#087750')
            else:
                label(L('模拟器已暂停。回到游戏后，按一次 Ctrl+P 继续。','Emulator paused. Return to the game and press Ctrl+P once.'),11,'#a54012')
        if self.static and row.get('static')=='hoenn_starter':
            label(L('等战斗菜单出现后再操作。打完对战，继续剧情并在游戏里保存，再导出 .sav。',
                    'Wait for the battle menu. Finish the battle, continue the story and save in game before exporting the .sav.'),10,'#485e76')
        else:
            label(L('完成捕捉或领取后，先在游戏里保存，再导出 .sav。','After catching or receiving it, save in game before exporting the .sav.'),10,'#485e76')
        actions=tk.Frame(box,bg='white')
        actions.pack(anchor='e',pady=(10,0))
        tk.Button(actions,text=L('关闭','Close') if window else L('知道了','OK'),command=win.destroy,padx=18,pady=3).pack(side='left')
        if window:
            def resume_game():
                from emulator.launcher import return_to_game
                # Do not toggle Pause or send keys. VBA may already be running.
                if self.game_window==window and not self.app.any_running() and return_to_game(*window):
                    win.destroy()
                else:
                    o.status.config(text=L('请手动点击本次 VBA 游戏画面。','Click the VBA game window for this hunt.'))
                    win.destroy()
            tk.Button(actions,text=L('回到游戏','Return to game'),command=resume_game,padx=18,pady=3,
                      fg='white',bg='#1963de',relief='flat').pack(side='left',padx=(10,0))
            win.bind('<Return>',lambda _:resume_game())
        win.bind('<Escape>',lambda _:win.destroy())
