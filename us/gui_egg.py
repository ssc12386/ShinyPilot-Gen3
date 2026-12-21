import queue,threading
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from i18n import L
from egg_tasks import dispatch,digest,index,checked_position,slot
from egg_data import read,GAMES,describe,is_shiny
from egg_session import EggSession, matches_ivs
from egg_predict import Forecast
from rng.names_en import species_en
from rng.names_zh import species_zh
from rng.pokemon import NATURES_EN,NATURES_ZH,gender_of
from rng.rom_data import RomData
import ability_names as abilities

def offspring_base(rom,parents):
    # Emerald generation rows only contain a PID. Use the ROM's reverse
    # evolution chain rather than showing the evolved parent's name.
    from struct import pack,unpack_from
    if not rom or not all(parents):return None
    a,b=parents
    if a['species']==132:parent=b
    elif b['species']==132:parent=a
    else:parent=next((p for p in parents if gender_of(p['pid'],rom.gender_ratio(p['species']))=='F'),None)
    if not parent:return None
    data=rom.rom
    first=data.find(pack('<HHH',4,16,2)+bytes(34)+pack('<HHH',4,32,3))
    if first<0 or first+411*40>len(data):return None
    previous={}
    for sp in range(1,412):
        for entry in range(first+(sp-1)*40,first+sp*40,8):
            target=unpack_from('<H',data,entry+4)[0]
            if target:previous.setdefault(target,sp)
    species=parent['species']
    for _ in range(5):
        if species not in previous:break
        species=previous[species]
    items=(a['item'],b['item'])
    if species==350 and 220 not in items:return 183
    if species==360 and 221 not in items:return 202
    return species

def egg_species(base,pid):
    return {29:32,387:386}.get(base,base) if pid&0x8000 else base

class EggPage:
    def __init__(self,app,page,games,button):
        self.app=app; self.root=app.root; self.games=games
        self.game_list=list(games);self.game=tk.StringVar(value=app.game.get())
        self.proc=self.session=self.path=self.data=self.rom=None
        self.last=self.game.get();self.rows=[];self.phase='';self.natures=L(NATURES_ZH,NATURES_EN)
        self.events=queue.Queue()
        import gui as G
        self.G=G
        self.choose_save=self.load
        self.run_selected=self.execute
        self.limit=tk.IntVar(value=500)
        G.action_row(page,self,'')
        row=self.b_capture.master
        self.b_wait=button(row,L('一键等蛋','Wait for egg'),lambda:self.submit('capture',wait_for_egg=True))
        guide=button(row,L('查看站位图','Position guide'),self.guide,'link')
        guide.pack(side='left',before=self.hint_lbl,padx=(10,0))
        self.note=self.hint_lbl
        self.note.pack_configure(expand=True)
        self.note.bind('<Configure>',lambda e:self.note.config(wraplength=max(140,e.width-8)))
        G.position_bar(page,self,L('使用说明','How to use'),'')
        left,right=G.hunt_body(page,self,self)
        self.run=self.b_run
        self.cancel=self.b_stop
        grid,r=G.condition_panels(self,left,first_row=1)
        self.badge=tk.Label(grid,bg=G.PANEL,fg=G.NAVY_DK,font=(G.FONT,10,'bold'),pady=4)
        self.badge.grid(row=0,column=0,columnspan=2,sticky='w')
        self.ck=grid.grid_slaves(row=1,column=0)[0]
        self.ck.config(command=self.refresh)
        self.fields=[grid.grid_slaves(row=i,column=1)[0] for i in (2,4,3)]
        self.fields.append(self.ability_box)
        for cb in self.fields[1:]:cb.bind('<<ComboboxSelected>>',lambda e:self.refresh())
        self.retry=self.b_search
        self.iv_widgets=[]
        for frame in grid.master.winfo_children():
            if frame is grid:continue
            for w in frame.winfo_children():
                if isinstance(w,(ttk.Combobox,ttk.Spinbox,tk.Button)):self.iv_widgets.append(w)
        for mode,val in self.ivs.values():
            for var in (mode,val):var.trace_add('write',self.filter_changed)
        self.actions=[self.b_import,self.b_capture,self.b_wait,guide]
        cols=[('wait',L('帧数','Frames'),88),('species',L('种类','Species'),155),
              ('gender',L('性别','Gender'),72),('nature',L('性格','Nature'),100),
              ('ability',L('特性','Ability'),116),('ivs',L('个体值','IVs'),200)]
        t=G.target_table(self,right,cols,'',display=[c[0] for c in cols])
        t.column('ivs',minwidth=178)
        sx=ttk.Scrollbar(t.master,orient='horizontal',command=t.xview)
        t.config(xscrollcommand=sx.set);sx.pack(side='bottom',fill='x',before=t)
        self.count=tk.Label(self.b_refresh.master,bg=G.PANEL,fg=G.MUTED,font=(G.FONT,9))
        self.count.pack(side='right',padx=6)
        self.progress=ttk.Progressbar(self.b_refresh.master,length=105)
        t.bind('<<TreeviewSelect>>',lambda e:self.buttons())
        t.bind('<Double-1>',self.double_click)
        t.bind('<Return>',lambda e:self.execute())
        self.reset()
        self.was_alive=False
        self.root.after(600,self.watch)
    def options(self):
        G=self.G
        w=tk.Toplevel(self.root,bg=G.PANEL,padx=18,pady=12)
        w.transient(self.root);w.title(L('孵蛋选项','Breeding options'))
        def line(text):
            tk.Label(w,text=text,justify='left',bg=G.PANEL,fg=G.NAVY_DK,font=(G.FONT,10)).pack(anchor='w',pady=4)
        line(L('显示结果上限（仅影响列表）','Display limit (list only)'))
        box=ttk.Combobox(w,values=[50,100,500,1000,5000,65536],state='readonly',textvariable=self.limit)
        box.pack(anchor='w');box.bind('<<ComboboxSelected>>',lambda e:self.refresh())
        if self.data:
            line(L('亲代个体值    HP / 攻 / 防 / 特攻 / 特防 / 速','Parents    HP / Atk / Def / SpA / SpD / Spe'))
            for m in self.data[0]:
                line(self.name(m)+'  '+self.sex_of(m)+'  '+self.natures[m['nature']]+'  '+' / '.join(map(str,describe(m)[2])) if m else L('未寄存','Empty'))
        line(L('导入同一存档后，可恢复上次搜索的位置和列表。','Import the same save to restore the previous position and list.'))
        b=G.flat_button(w,L('恢复上次位置和列表','Restore position and results'),lambda:(w.destroy(),self.launch(True)))
        b.pack(fill='x',pady=4)
        if not self.path or getattr(self.session,'finished',False) or self.proc or not index(self.session).is_file():b.config(state='disabled')
        G.flat_button(w,L('关闭','Close'),w.destroy).pack(pady=5)
    def start(self,mode):
        if mode=='manual':return self.launch()
        if mode=='search':
            if not self.ready or not self.rows:return
            if self.iv_rules() is None:return
            try:count=self.G.parse_frames(self.max_wait.get())
            except ValueError as exc:self.message(str(exc),'err');return
            if count>self.searched:
                self.message(L('超出已记录范围，请点「刷新目标」重新采集。','Range exceeds saved data. Refresh targets.'));return
            self.refresh()
            self.message(L('已用上次读取的结果重新筛选。','Filtered saved results.') if self.tree.get_children() else L('没有符合条件的目标，请放宽筛选。','No matches. Relax filters.'))
            return
        self.capture()
    def detach(self):
        if self.active() and not getattr(self.session,'finished',False):
            try:self.session.c.call('RELEASE ; PASS 1 ; QUIT',timeout=2)
            except Exception:pass
            try:self.session.v.stop_wild_bridge()
            except Exception:pass
    def message(self,text,tag=None):
        self.note.config(text=text)
        self.G.append_log(self.out,text+'\n',tag)
    def double_click(self,event):
        item=self.tree.identify_row(event.y)
        if item and self.tree.identify_region(event.x,event.y)=='cell':
            self.tree.selection_set(item);self.execute()
        return 'break'
    def filter_changed(self,*args):
        if not self.proc and self.phase!='generate':self.refresh()
    def iv_rules(self,quiet=False):
        rules=[]
        for stat,(mode,value) in self.ivs.items():
            if mode.get()==L('不指定','Any'):continue
            try:
                n=int(value.get())
                if not 0<=n<=31:raise ValueError
            except ValueError:
                if not quiet:self.message(L('个体值请输入 0 到 31 的整数。','Enter IVs from 0 to 31.'),'err')
                return None
            rules.append((stat,[L('等于','='),L('至少','≥'),L('至多','≤')].index(mode.get()),n))
        return tuple(rules)
    def watch(self):
        if not self.proc:
            live=bool(self.active())
            if self.was_alive and not live:
                self.rows=[];self.phase='';self.ready=None
                self.message(L('模拟器已关闭。','Emulator closed.'))
                self.refresh()
            self.was_alive=live
            self.buttons()
        self.root.after(600,self.watch)
    def details(self):
        slug,code,rom,_=self.games[self.game.get()]
        return GAMES[['emerald','ruby','sapphire','firered','leafgreen'].index(slug)],code,rom
    def reset(self):
        self.was_alive=False
        self.searched=0;self.ready=None
        self.out.clear()
        self.child_base=None
        abilities.choices(self,None,[])
        self.path=self.session=self.data=self.rom=None;self.phase='';self.rows=[]
        self.set_offspring()
        self.update_guide()
        self.message(L('导入存档后游戏会自动打开。','Import a save to launch the game.'))
        self.status.config(text=L('就绪','Ready'));self.progress['value']=0
        self.refresh()
    def guard(self):
        if self.app.any_running():return False
        return True
    def active(self):return self.session and self.session.alive()
    def on_game(self):
        if self.game.get()==self.last:return
        if self.active() or self.proc:
            self.game.set(self.last)
            messagebox.showinfo('Shiny Pilot',L('请先保存并关闭孵蛋模拟器。','Save and close the breeding emulator first.'));return
        self.last=self.game.get();self.reset()
    def update_guide(self):
        code=self.details()[1]
        self.b_wait.pack_forget()
        if code.startswith('BPE'):
            self.b_capture.config(text=L('◎  开始刷闪','◎  Start hunt'))
            tip=L('绿宝石在生蛋时决定闪光。爷爷还没有蛋时，在 117 号道路栅栏缺口下方站好，下车、关菜单，点「开始刷闪」。\n先选生蛋目标，生成蛋后再选领取目标。已经有蛋时，只能刷个体值。',
                  'Emerald locks shininess at generation. Before an egg is ready, stand below the fence gap on Route 117.\nDismount, close menus and click Start hunt. Choose a generation target, then a pickup target for IVs.')
        else:
            self.b_capture.config(text=L('◎  读取当前位置','◎  Read current position'))
            self.b_wait.pack(side='left',before=self.b_capture,padx=(0,10))
            where=L('四之岛','Four Island') if code.startswith(('BPR','BPG')) else L('117 号道路','Route 117')
            tip=L(f'领蛋时决定闪光。爷爷有蛋时，站在他正下方，面朝他，别按 A，点「读取当前位置」。选一行，点「刷选中目标」。\n还没有蛋？寄存两只亲代，在{where}按图站好，点「一键等蛋」。工具会自动走到爷爷面前，列出领取目标。',
                  f'Shininess is set at pickup. Face the man from below without pressing A. Click Read current position and run a target.\nNo egg yet? Deposit two parents, stand as shown ({where}) and click Wait for egg. Choose a target to collect it.')
        self.save_lbl.config(text=tip)
    def guide(self):
        code=self.details()[1]
        em=code.startswith('BPE')
        island=code.startswith(('BPR','BPG'))
        win=tk.Toplevel(self.root)
        win.title(L('孵蛋刷闪 · 怎么站','Breeding · Where to stand'))
        win.transient(self.root)
        win.configure(bg='white')
        def line(parent,text,bold=False):
            tk.Label(parent,text=text,bg='white',fg='#1f3354',anchor='w',justify='left',
                     font=('Microsoft YaHei UI',10,'bold' if bold else 'normal'),wraplength=480).pack(fill='x',pady=4)
        box=tk.Frame(win,bg='white')
        box.pack(padx=16,pady=10)
        line(box,L('先寄存两只可以生蛋的宝可梦，队伍至少留一个空位。','Deposit compatible parents and leave a free party slot.'))
        tabs=ttk.Notebook(box)
        tabs.pack(fill='x',pady=5)
        def panel(title,key,steps):
            page=tk.Frame(tabs,bg='white')
            tabs.add(page,text=title)
            shot = Path(__file__).resolve().parent / 'assets' / 'static_shots' / ('egg_' + key + '.png')
            if key and shot.is_file():
                img=tk.PhotoImage(file=str(shot)).zoom(2)
                pic=tk.Label(page,image=img,bg='white',borderwidth=0)
                pic.image=img
                pic.pack(pady=5)
            line(page,steps,True)
        if em:
            panel(L('生蛋前 · 117 号道路','Before generation · Route 117'),'walk',
                  L('绿宝石在生蛋时决定闪光。爷爷还没有蛋时，站在栅栏缺口下方的土路上 (46, 7) 或 (47, 7)，下车并关闭菜单。点「开始刷闪」，选中生蛋目标后点「刷选中目标」。等工具走到爷爷面前，再选一次领取目标。',
                    'Emerald locks shininess at generation. Before an egg is ready, dismount below the fence gap at (46, 7) or (47, 7). Close menus, click Start hunt and run a generation target. Then choose a pickup target.'))
            panel(L('已有蛋 · 117 号道路','Pending egg · Route 117'),'pickup',
                  L('这枚蛋的闪光和性格已固定。若只想刷个体值，站在爷爷正下方，面朝他，别按 A，点「开始刷闪」查看领取目标。',
                    'Shininess and nature are already fixed. To search for IVs, face the man from below without pressing A. Click Start hunt to list pickup targets.'))
        else:
            place=L('四之岛','Four Island') if island else L('117 号道路','Route 117')
            pos='(16, 15)' if island else '(47, 7)'
            panel(L('领蛋前 · ','Pickup · ')+place,'island' if island else 'rs',
                  L('领蛋时决定闪光。爷爷有蛋后，紧挨着站在他正下方，面朝他，别按 A。点「读取当前位置」，勾选「仅闪光」，选中一行后点「刷选中目标」。',
                    'Shininess is set at pickup. Once an egg is ready, face the man from directly below. Do not press A. Click Read current position, enable Shiny only, select a row and run it.'))
            panel(L('一键等蛋 · ','Wait for egg · ')+place,'island_walk' if island else 'rs_walk',
                  L(f'爷爷还没有蛋时，站在图中的 {pos}，下车并关闭菜单，点「一键等蛋」。工具会自动走路等蛋、走到爷爷面前并列出领取目标。选好目标再点「刷选中目标」领取。',
                    f'If no egg is ready, dismount at {pos} as shown and close menus. Click Wait for egg. The tool walks until an egg is ready, approaches the man and lists targets. Select a row and run it to collect the egg.'))
        if self.data:
            pending=bool(self.data[2])
            tabs.select(int(pending if em else not pending))
        line(box,L('搜索时请勿操作模拟器。领蛋成功后请在游戏内保存。孵化需手动完成。',
                   'Leave the emulator alone during search. Save in-game after pickup. Hatch manually.'))
        ttk.Button(box,text=L('关闭','Close'),command=win.destroy).pack(pady=5)
        win.bind('<Escape>',lambda e:win.destroy())
        win.update_idletasks()
        win.geometry('+%d+%d'%(max(0,(win.winfo_screenwidth()-win.winfo_reqwidth())//2),max(0,(win.winfo_screenheight()-win.winfo_reqheight())//2)))
    def load(self):
        if not self.guard() or self.active():return
        f=filedialog.askopenfilename(filetypes=[('GBA','*.sav')])
        if f:return self.import_file(f)
    def import_file(self,f):
        self.reset()
        game,code,rom=self.details()
        try:
            self.session=EggSession(rom,code,f)
            self.session.folder.mkdir(parents=True,exist_ok=False)
            self.session.save=self.session.folder/'input.sav'
            if Path(f).stat().st_size not in (65536,65552,131072,131088):raise ValueError(L('请选择原版游戏 .sav 存档。','Select a valid .sav file.'))
            self.session.save.write_bytes(Path(f).read_bytes())
            self.source_hash=digest(self.session.save)
            d=read(self.session.save,game)
            self.rom=RomData(rom)
            self.path=f;self.show(d);self.imported()
        except Exception as e:
            self.reset();self.message(str(e),'err');return False
        return True
    def set_offspring(self,base=None,pid=None):
        if not base:
            label='—'
        elif pid is None and base in (29,387):
            label=' / '.join(self.name({'species':egg_species(base,n)}) for n in (0,0x8000))
        else:
            label=self.name({'species':egg_species(base,pid or 0)})
        self.badge.config(text=L('子代：','Offspring: ')+label)

    def show(self,d):
        self.data=d
        pp,party,pid=d[:3]
        self.child_base=offspring_base(self.rom,pp)
        self.set_offspring(self.child_base,pid or None)
        self.phase='party';self.rows=[('-',m) for m in party if m['is_egg']]
        self.update_abilities()

    def update_abilities(self):
        ids={egg_species(self.child_base,n) for n in (0,0x8000)} if self.child_base else set()
        if self.phase=='party':
            ids.update(mon['species'] for _,mon in self.rows)
        abilities.choices(self,self.games[self.game.get()][2],ids)

    def imported(self):
        self.message(L('已导入存档副本。','Save copy imported.'))
        self.refresh()
    def name(self,m):return L(species_zh(m['species']),species_en(m['species'])) or str(m['species'])
    def sex_of(self,m):return {'M':'♂','F':'♀'}.get(gender_of(m['pid'],self.rom.gender_ratio(m['species'])),'—')
    def buttons(self):
        active=self.active();idle=not self.proc
        playable=active and not getattr(self.session,'finished',False)
        for b,ok in zip(self.actions,[not active,playable,playable,True]):
            b.config(state='normal' if idle and ok else 'disabled')
        self.retry.config(state='normal' if idle and self.ready and self.rows else 'disabled')
        self.b_refresh.config(state=self.b_capture['state'])
        self.G.set_running_dot(self,not idle)
        for w in self.iv_widgets:
            w.config(state=('readonly' if isinstance(w,ttk.Combobox) else 'normal') if idle else 'disabled')
        self.cancel.config(state='normal' if self.proc in ('capture','generate','pickup') else 'disabled')
        if idle and self.phase=='generate' and self.child_base in (29,387):
            selected=self.tree.selection()
            self.set_offspring(self.child_base,self.rows[int(selected[0])][1]['pid'] if selected else None)
        self.G.run_button_state(self.run,idle and active and self.ready and self.phase in ('generate','pickup') and self.tree.selection())
        self.ck.config(state='normal' if idle else 'disabled')
        for i,cb in enumerate(self.fields):cb.config(state=('normal' if i==0 else 'readonly') if idle else 'disabled')
    def refresh(self):
        t=self.tree;t.delete(*t.get_children())
        rules=self.iv_rules(True) if self.phase!='generate' else ()
        b,g=[f.current() for f in self.fields[1:3]]
        wanted=abilities.selected(self)
        def ability_of(mon,species):
            if not species:return None
            return abilities.resolve(abilities.pair(self.rom,species),mon.get('ability_bit',mon.get('pid',0)&1))
        n=0
        limit=self.limit.get()
        try:count=self.G.parse_frames(self.max_wait.get())
        except ValueError:count=0
        only=self.shiny.get()
        rows=enumerate(self.rows)
        if isinstance(self.rows,Forecast):
            rows=self.rows.visible(count,self.data[3],self.data[4],only,b,rules or ())
        want_sex=self.fields[2].get()[-1] if g else None
        if isinstance(self.rows,Forecast) and self.rows.template and (rules is None or
                (wanted and wanted!=ability_of(self.rows.template,self.rows.template['species'])) or
                (g and self.sex_of(self.rows.template)!=want_sex)):
            rows=()
        base=self.child_base if self.phase=='generate' else None
        for i,(wait,mon) in rows:
            if n>=limit or (self.ready and wait>=count):break
            shiny=is_shiny(mon['pid'],self.data[3],self.data[4])
            if (only and not shiny) or (b and b-1!=mon['nature']):continue
            species=mon.get('species') or egg_species(base,mon['pid'])
            name=(self.name({'species':species})+L('的蛋',' Egg')) if species else L('待生成的蛋','Pending egg')
            ability=ability_of(mon,species)
            if wanted and wanted!=ability:continue
            # Generation rows already have a PID. IVs are only known at pickup.
            gender=self.sex_of({'species':species,'pid':mon['pid']}) if species else '—'
            if g and gender!=want_sex:continue
            iv='—'
            if 'ivs' in mon:
                if rules is None or not matches_ivs(mon,rules):continue
                iv='/'.join(map(str,describe(mon)[2]))
            t.insert('','end',iid=str(i),values=(wait,self.G.species_cell(name,shiny),gender,self.natures[mon['nature']],abilities.name(ability),iv),tags=('b' if n%2 else 'a',));n+=1
        self.visible_count=n
        self.count.config(text=({'generate':L('生蛋帧','Generation'),'pickup':L('领取帧','Pickup'),'party':L('队伍中的蛋','Party eggs')}.get(self.phase,'')+'  %d / %d'%(n,len(self.rows))) if self.rows else '')
        self.buttons()
    def launch(self,resume=False):
        if not self.guard() or not self.path or (self.active() and not resume):return
        s=self.session
        if not s.save.is_file() or digest(s.save)!=self.source_hash:
            self.message(L('存档副本已变化，请重新导入。','Save changed. Import again.'),'err');return
        if resume and self.active():
            if getattr(s,'finished',False):return
            try:checked_position(s)
            except ValueError as exc:return self.message(str(exc),'err')
            if not messagebox.askokcancel(L('恢复上次位置','Restore position'),
                    L('将回到上次搜索时的画面。未保存的游戏进度会丢失，确定恢复吗？',
                      'Restore the previous search position? Unsaved progress will be lost.'),parent=self.root):return
            def restore_open_game():
                try:return dispatch(s,dict(op='resume'),self.abort,self.progress_event)
                finally:
                    if s.alive():s.c.chain('RELEASE','PASS 1',timeout=3)
            self.ready=None;self.rows=[];self.phase='';self.refresh()
            return self.job('resume',restore_open_game)
        if getattr(s,'v',None):
            fresh=EggSession(s.rom,s.code,s.save)
            fresh.folder.mkdir(parents=True,exist_ok=False)
            fresh.save=fresh.folder/'input.sav';fresh.save.write_bytes(s.save.read_bytes())
            self.session=s=fresh
        self.ready=None;self.rows=[];self.phase='';self.refresh()
        def open_game():
            if resume:checked_position(s)
            s.start(progress=self.progress_event)
            if resume:
                try:return dispatch(s,dict(op='resume'),self.abort,self.progress_event)
                except Exception:
                    # This instance was opened solely to restore the checkpoint.
                    if s.alive():
                        s.v.kill()
                        s.v.proc.wait(4)
                    raise
            return {}
        self.job('resume' if resume else 'open',open_game)
    def capture(self):self.submit('capture')
    def submit(self,op,row=None,wait_for_egg=False):
        if not self.guard() or not self.active() or getattr(self.session,'finished',False):return
        s=self.session
        rules=self.iv_rules()
        if rules is None:return
        nature,gender=[f.current() for f in self.fields[1:3]]
        args=[self.shiny.get(),nature-1 if nature else None,self.fields[2].get()[-1] if gender else None,abilities.selected(self)]
        try:count=self.G.parse_frames(self.max_wait.get())
        except ValueError as exc:self.message(str(exc),'err');return
        req=dict(op=op,count=count,filters=args,rules=rules,ready=self.ready,row=row,wait_for_egg=wait_for_egg)
        self.ready=None;self.rows=[];self.phase='';self.refresh()
        def task():
            if not s.save.is_file() or digest(s.save)!=self.source_hash:raise ValueError(L('存档已变化，请重新导入。','Save changed. Import again.'))
            original=slot(s,10).stat().st_mtime_ns if slot(s,10).exists() else None
            try:
                result=dispatch(s,req,self.abort,self.progress_event)
            except Exception:
                if op=='pickup' and slot(s,10).exists() and slot(s,10).stat().st_mtime_ns!=original:
                    result=dict(received=True,row=row)
                else:
                    if s.alive():
                        try:s.c.chain('RELEASE','PASS 1',timeout=3)
                        except Exception:s.v.stop_wild_bridge();s.finished=True
                    raise
            if result.get('received'):
                s.finished=True
                s.received_row=result.get('row')
                try:result['released']=s.v.stop_wild_bridge()
                except Exception:result['released']=False
            return result
        self.job(op,task,wait_for_egg=wait_for_egg)
    def execute(self):
        if not self.guard() or not self.active() or not self.ready or not self.tree.selection() or self.phase not in ('generate','pickup'):return
        key=self.tree.selection()[0]
        row=self.rows[int(key)]
        token=self.ready
        desc='   '.join(str(v) for v in self.tree.item(key,'values'))
        question=L('生成这枚蛋，然后自动列出领取目标？','Generate this egg and list pickup results?') if self.phase=='generate' else L('领取选中的蛋？','Collect the selected egg?')
        if not messagebox.askyesno(L('执行目标','Run target'),question+'\n\n'+desc,parent=self.root):return
        if self.ready==token and self.tree.exists(key) and self.tree.selection()==(key,):self.submit(self.phase,row)
    def stop(self):
        if self.proc:
            self.abort.set()
            self.wait_progress.end()
            self.status.config(text=L('正在停止并恢复游戏…','Stopping and restoring…'))
    def progress_event(self,msg,n,limit):self.events.put(('progress',(msg,n,limit)))
    def job(self,mode,fn,wait_for_egg=False):
        self.last_step=None
        self.out.begin(mode)
        self.wait_progress.begin()
        self.progress.pack(side='right',padx=5)
        self.proc=mode;self.abort=threading.Event();self.buttons()
        self.progress['value']=0;self.status.config(text=L('处理中，请勿操作模拟器','Working. Do not touch VBA.'))
        self.message({'open':L('正在打开游戏…','Opening game…'),'resume':L('正在核对存档与位置记录…','Checking saved position…'),
            'capture':L('正在等蛋，列出目标后再由你选择领取。','Waiting for an egg. You choose when to collect it.') if wait_for_egg else L('正在读取当前位置…','Reading position…'),
            'pickup':L('正在领取选中的蛋…','Collecting egg…'),'generate':L('正在生成选中的蛋…','Generating egg…')}[mode])
        def work():
            try:self.events.put(('done',fn()))
            except Exception as exc:self.events.put(('error',str(exc)))
        threading.Thread(target=work,daemon=True).start();self.root.after(60,self.pump)
    def pump(self):
        while not self.events.empty():
            kind,v=self.events.get()
            if kind=='progress':
                msg,n,m=v
                if self.last_step!=msg:
                    self.last_step=msg;self.G.append_log(self.out,msg+'\n')
                if self.abort.is_set():continue
                if msg==L('正在前往目标帧','Advancing to target frame'):
                    self.progress.pack_forget()
                    self.wait_progress.show('wait',n,m)
                    continue
                self.wait_progress.hide()
                if not self.progress.winfo_manager():self.progress.pack(side='right',padx=5)
                self.status.config(text='%s   %d / %d'%(msg,n,m))
                self.progress['value']=100*n/max(1,m);continue
            self.wait_progress.end()
            self.progress.pack_forget()
            mode=self.proc;self.proc=None;self.progress['value']=0
            self.status.config(text=L('就绪','Ready'))
            self.out.end('stop' if self.abort.is_set() or (kind=='done' and v.get('stopped')) else 0)
            if kind=='error':
                self.rows=[];self.phase='';self.ready=None
                if self.abort.is_set():
                    self.message(L('已停止，请重新读取当前位置。','Stopped. Read the position again.'))
                else:
                    self.out.append(v+'\n','err')
                    self.note.config(text=self.out.failed('breed' if mode=='capture' else mode, v))
            elif mode=='open':
                if self.session.em:
                    tip=L('爷爷有蛋了，闪光已固定。' if self.data[2] else '生蛋前按图站好，点「开始刷闪」。',
                          'Pending egg: shininess is fixed.' if self.data[2] else 'Stand as shown and click Start hunt.')
                elif self.data[2]:
                    tip=L('已有蛋，面朝爷爷点「读取当前位置」。','Egg ready. Face the man and read your position.')
                else:
                    tip=L('还没有蛋，按图站好后点「一键等蛋」。','Stand as shown and click Wait for egg.')
                self.message(tip,'ok')
            else:
                if v.get('data'):self.show(v['data'])
                if v.get('received'):
                    self.phase='party';self.rows=[v['row']] if v.get('row') else []
                    egg=v['row'][1] if v.get('row') else None
                    if egg:self.set_offspring(egg['species'],0)
                    if v['released']:self.message(L('已核对并自动保存。请在游戏内保存。','Verified and saved. Save in-game.'),'ok')
                    else:self.message(L('已自动保存。请在 Lua 窗口点停止，再回游戏保存。','Saved. Stop Lua manually, then save in-game.'),'err')
                elif v.get('stopped'):
                    self.message(L('已停止，未领取。已生成的蛋会保留，请重新读取当前位置。','Stopped before pickup. Any pending egg is retained. Read position again.'))
                elif v.get('ready'):
                    self.ready=v['ready'];self.searched=v['count'];self.phase=v['phase'];self.rows=Forecast.load(v['rows'])
                    self.max_wait.set(str(self.searched))
                    self.message(L('选中生蛋目标后点「刷选中目标」，工具会自动接着搜索领取帧。','Run a generation target to search pickup frames automatically.') if self.phase=='generate' else L('选中一行后点「刷选中目标」，或双击该行领取。','Select a row and run it, or double-click to collect.'))
                else:self.message(v.get('message',L('请重新读取当前位置。','Read position again.')))
            self.update_abilities()
            self.refresh()
            if kind=='done' and v.get('received'):
                row=v.get('row')
                description=''
                if row:
                    mon=row[1]
                    species=self.name(mon)
                    if is_shiny(mon['pid'],self.data[3],self.data[4]):
                        species='★ '+species
                    description=species+'   '+self.natures[mon['nature']]
                    if 'ivs' in mon:
                        description+=L('   个体值 ', '   IVs ')+'/'.join(map(str,describe(mon)[2]))
                instruction=L('先在游戏中保存，等保存完成后再点「一键导出」。',
                              'Save in game, wait for saving to finish, then click Quick export.')
                if not v.get('released'):
                    instruction=L('请先在 Lua 窗口点击停止。','Click Stop in the Lua window first. ')+instruction
                self.note.config(text=instruction)
                messagebox.showinfo(L('已领取宝可梦蛋','Egg received'),(description+'\n\n' if description else '')+instruction,parent=self.root)
            if self.ready and not self.tree.get_children():
                self.message(L('当前筛选没有匹配结果。可放宽条件重新筛选，或扩大范围后刷新目标。','No matches. Relax filters or increase range and refresh.'))
            return
        self.root.after(60,self.pump)
